"""1978 Gamma World 1st Edition Wasteland Hex Crawl & Expedition Engine.

Pure Python rules module (no FastAPI imports). All public functions are pure and
non-mutating: they return ``(result_dict, updated_character)`` without altering
the caller's ``CharacterSheet`` instance.
"""

from __future__ import annotations

import copy
import random
import uuid
from typing import Any

from app.engine.artifacts import roll_random_artifact, roll_salvage
from app.engine.campaign_presets import build_mutant_flora_encounter
from app.engine.characters import (
    CharacterSheet,
    CharacterType,
    InventoryItem,
    default_campaign_stats,
)
from app.engine.creatures import roll_creature_encounter
from app.engine.data_store import GameData
from app.engine.dice import roll_dice
from app.engine.encounters import TERRAIN_LABELS, roll_reaction, roll_terrain_encounter
from app.engine.equipment import canonical_supply_notes
from app.engine.expedition_flavor import (
    narrate_advanced_medical,
    narrate_alliance_encounter,
    narrate_antidote_treatment,
    narrate_camp_rest,
    narrate_expedition_end,
    narrate_expedition_start,
    narrate_hex_travel,
    narrate_mutation_manifest,
    narrate_parley_or_evade,
    narrate_poison_event,
    narrate_radiation_event,
    narrate_scavenge,
    narrate_vault_objective,
)
from app.engine.experience import award_experience, get_experience_status
from app.engine.field_gear import (
    attempt_robot_hijack,
    get_available_field_abilities,
    recruit_hijacked_robot_as_companion,
    resolve_robot_operational_mode,
)
from app.engine.haven_siege import get_haven_siege_status
from app.engine.inventory_state import MAX_CURRENCY_VALUE
from app.engine.logistics import (
    award_companion_bond_xp,
    build_logistics_status,
    compute_companion_bond_info,
    consume_trail_ration,
    count_trail_rations,
)
from app.engine.nemeses import (
    advance_nemeses_after_expedition,
    build_nemesis_combat_creature,
    get_campaign_nemeses_view,
    get_nemesis_in_sector,
    resolve_nemesis_clash_outcome,
)
from app.engine.solo_campaign import (
    advance_faction_clocks_after_expedition,
    compute_effective_contract_domars,
    compute_effective_curiosity_offer,
    compute_effective_robot_repair_cost,
    compute_effective_supply_cost,
    compute_haven_prosperity,
    ensure_active_campaign_for_expedition,
    extract_permanent_explorer_flags,
    get_active_campaign,
    get_active_campaign_modifiers,
    get_campaign_presets_catalog,
    get_campaign_spine_status,
    get_campaign_summary,
    get_faction_clocks_view,
    get_frontier_memory_view,
    get_haven_facility_catalog,
    get_haven_upgrade_ranks,
    has_active_campaign,
    record_endless_vault_clear,
    record_expedition_in_frontier_memory,
    recover_signal_fragment,
    sync_campaign_spine_progress,
)
from app.engine.survival import (
    POISON_HAZARD_KINDS,
    apply_advanced_medical_device,
    apply_antidote_treatment,
    apply_poison_exposure,
    apply_radiation_exposure,
    is_antidote_item_name,
    is_cur_in_item_name,
    is_explorer_in_stasis,
    tick_survival_day,
)
from app.engine.vault_delve import (
    is_vault_delve_active,
    preview_vault_installation,
    resolve_delve_guardian_combat_return,
    start_vault_delve,
)
from app.engine.vehicles import (
    apply_vehicle_travel_step,
    can_vehicle_sprint_to_hex,
    compute_reachable_sprint_hexes,
    get_active_vehicle,
    get_motor_pool_view,
    sync_vehicle_into_character,
)
from app.engine.workshop import (
    build_combat_creature_from_robot,
    evaluate_robot_clearance,
    get_active_companion_robot,
    roll_companion_robot,
)
from app.engine.workshop_store import assign_robot_to_character, repair_companion_on_character
from app.engine.world_lore import (
    CAMPFIRE_SCENE_IMAGE,
    HAVEN_NPCS,
    HAVEN_SUPPLIES,
    HOMECOMING_EVAC_SCENE_IMAGE,
    HOMECOMING_VICTORY_SCENE_IMAGE,
    SECTOR_NAMES_ALL,
    VIGNETTE_BY_ID,
    adjust_faction_reputation,
    appraise_curiosity_item,
    build_frontier_bulletin,
    build_npc_contextual_greeting,
    discover_lore_entry,
    enrich_expedition_map,
    ensure_expedition_living_fields,
    evaluate_alliance_standing,
    generate_campfire_reflection,
    generate_companion_banter,
    get_sector_profile,
    get_signature_field_choices,
    get_weather_modifiers,
    parse_salvage_domar_pouch,
    pick_alliance_envoy_dialogue,
    pick_wasteland_vignette,
    refresh_explorer_titles,
    resolve_alliance_emblem_url,
    resolve_curiosity_interaction,
    resolve_haven_npc,
    resolve_haven_scene_image,
    resolve_scene_image,
    roll_sector_weather,
    sync_sector_contract_progress,
)

WATCH_LABELS: dict[int, str] = {
    1: "Dawn",
    2: "Morning",
    3: "Midday",
    4: "Afternoon",
    5: "Dusk",
    6: "Night",
}

SECTOR_NAMES: tuple[str, ...] = SECTOR_NAMES_ALL

HEX_NEIGHBOR_OFFSETS: tuple[tuple[int, int], ...] = (
    (1, 0),
    (1, -1),
    (0, -1),
    (-1, 0),
    (-1, 1),
    (0, 1),
)

CANONICAL_TERRAINS: tuple[str, ...] = (
    "clear",
    "forest",
    "mountains",
    "desert",
    "water_areas",
    "ruins",
    "radioactive_zones",
)

_TERRAIN_WEIGHTS: tuple[tuple[str, int], ...] = (
    ("clear", 22),
    ("forest", 20),
    ("mountains", 14),
    ("desert", 14),
    ("water_areas", 12),
    ("ruins", 10),
    ("radioactive_zones", 8),
)

_RUIN_CACHE_LABELS: tuple[str, ...] = (
    "Shattered Storage Vault",
    "Collapsed Transit Cache",
    "Ancient Supply Bunker",
    "Ruin Salvage Locker",
)

_ALLIANCE_OUTPOST_LABELS: tuple[str, ...] = (
    "Cryptic Alliance Post",
    "Faction Field Outpost",
    "Hidden Banner Camp",
)

_RAD_HOTSPOT_LABELS: tuple[str, ...] = (
    "Glowing Slag Crater",
    "Isotope Spill Basin",
    "Cherenkov Fallout Pit",
)

_MEDICAL_BUNKER_LABELS: tuple[str, ...] = (
    "Ancient Medical Bunker",
    "Pre-Cataclysm Triage Clinic",
)

_VAULT_OBJECTIVE_LABELS: tuple[str, ...] = (
    "Ancient Vault Spire",
    "Sealed Vault Complex",
    "Pre-Cataclysm Archive Vault",
)

_VALID_CHOICE_IDS: frozenset[str] = frozenset(
    {
        "parley",
        "evade",
        "stage_override",
        "hijack_robot",
        "bind_hijacked_robot",
        "parley_alliance",
        "accept_aid",
        "trade_domars",
        "slip_away",
        "use_rejuv_bay",
        "scavenge_bunker",
        "breach_vault",
        "enter_vault_delve",
        "rescue_triage",
        "use_antidote",
        "use_cur_in",
        "dismiss",
        "sig_force_barrier",
        "sig_psychic_link",
        "sig_stealth_mobility",
        "sig_energy_tech",
        "sig_mutant_might",
        "sig_wild_senses",
        "sig_psh_biometrics",
        "sig_beast_instinct",
        "vig_primary",
        "vig_secondary",
        "vig_safe",
    }
)

_SIGNATURE_CHOICE_IDS: frozenset[str] = frozenset(
    {
        "sig_force_barrier",
        "sig_psychic_link",
        "sig_stealth_mobility",
        "sig_energy_tech",
        "sig_mutant_might",
        "sig_wild_senses",
        "sig_psh_biometrics",
        "sig_beast_instinct",
    }
)

_VIGNETTE_CHOICE_IDS: frozenset[str] = frozenset({"vig_primary", "vig_secondary", "vig_safe"})

HAVEN_RUMOR_COST_DOMARS = 15

_BLOCKING_ENCOUNTER_TYPES: frozenset[str] = frozenset(
    {"encounter", "ambush", "robot", "alliance", "rescue_beacon"}
)

MAX_JOURNAL_ENTRIES = 120


class ExpeditionAlreadyActiveError(ValueError):
    """Raised when launching an expedition while another sector expedition is already active."""


class ExpeditionConflictError(ValueError):
    """Raised when a combat return or encounter transition conflicts with active expedition state."""


def _is_combat_eligible_event(ev: dict[str, Any] | None) -> bool:
    """Return True if ``ev`` is an unresolved expedition event eligible for Combat Arena return."""
    if not isinstance(ev, dict) or bool(ev.get("resolved")):
        return False
    if any(
        isinstance(c, dict) and str(c.get("id") or "").strip().lower() == "fight_arena"
        for c in (ev.get("choices") or [])
    ):
        return True
    if bool(str(ev.get("creature_slug") or "").strip()):
        return True
    encounter = ev.get("encounter")
    if isinstance(encounter, dict) and bool(encounter.get("creature_slug")):
        return True
    event_type = str(ev.get("event_type") or "").strip().lower()
    return event_type in ("encounter", "monster", "ambush", "wild_robot", "combat")


def is_explorer_fallen(character: CharacterSheet) -> bool:
    """Return True if the explorer is at <= 0 HP or has an active fatal affliction."""
    if int(character.current_hp) <= 0:
        return True
    for hazard in character.active_hazards:
        if not isinstance(hazard, dict):
            continue
        if (
            bool(hazard.get("fatal"))
            or bool(hazard.get("lethal_expired"))
            or str(hazard.get("note") or "").strip().lower() == "radiation_fatal"
        ):
            return True
    return False


def has_blocking_encounter(expedition: dict[str, Any] | None) -> dict[str, Any] | None:
    """Return the active unresolved encounter if it blocks map travel and hex actions."""
    if not isinstance(expedition, dict):
        return None
    pending = expedition.get("pending_event")
    if not isinstance(pending, dict):
        return None
    if pending.get("resolved", False):
        return None
    event_type = str(pending.get("event_type") or "").strip().lower()
    choices = pending.get("choices")
    if event_type in _BLOCKING_ENCOUNTER_TYPES and isinstance(choices, list) and len(choices) > 0:
        return pending
    return None


def hex_distance(q1: int, r1: int, q2: int, r2: int) -> int:
    """Return axial hex grid distance between ``(q1, r1)`` and ``(q2, r2)``."""
    return (abs(q1 - q2) + abs(q1 + r1 - q2 - r2) + abs(r1 - r2)) // 2


def format_hex_coord(q: int, r: int) -> str:
    """Format axial coordinates for journal and UI display."""
    return f"({q}, {r})"


def _resolve_rng(rng: random.Random | None) -> random.Random:
    return rng if rng is not None else random.Random()


def _clamp_attr(value: int) -> int:
    return max(3, min(18, int(value)))


def _event_id(rng: random.Random) -> str:
    return f"evt-{rng.getrandbits(32):08x}"


def _terrain_label(terrain: str) -> str:
    return TERRAIN_LABELS.get(terrain, terrain.replace("_", " ").title())


def _get_companion_info(
    character: CharacterSheet,
) -> tuple[dict[str, Any] | None, str | None, bool, bool]:
    robot = get_active_companion_robot(character)
    if robot is None:
        return None, None, False, False
    features = {str(f).strip().lower() for f in (robot.get("features") or [])}
    robot_name = str(robot.get("name") or "").strip() or None
    return (
        robot,
        robot_name,
        "sensor_targeting" in features,
        "medical_patch" in features,
    )


def _find_hex(expedition: dict[str, Any], q: int, r: int) -> dict[str, Any] | None:
    for entry in expedition.get("hexes", []):
        if int(entry.get("q", 999)) == q and int(entry.get("r", 999)) == r:
            return entry
    return None


def _reveal_around(expedition: dict[str, Any], center_q: int, center_r: int, radius: int) -> None:
    for entry in expedition.get("hexes", []):
        if hex_distance(center_q, center_r, int(entry["q"]), int(entry["r"])) <= radius:
            entry["scouted"] = True


def _stack_inventory_item(
    inventory: list[InventoryItem],
    name: str,
    notes: str = "",
    quantity: int = 1,
) -> tuple[list[InventoryItem], int]:
    copied = [item.model_copy() for item in inventory]
    norm_name = name.strip().lower()
    canonical_note = canonical_supply_notes(name)
    resolved_notes = canonical_note if canonical_note else notes.strip()
    for idx, entry in enumerate(copied):
        if entry.name.strip().lower() == norm_name:
            if canonical_note or entry.notes.strip() == resolved_notes:
                copied[idx] = entry.model_copy(
                    update={
                        "quantity": entry.quantity + quantity,
                        "notes": (canonical_note or entry.notes)[:500],
                    }
                )
                return copied, idx
    copied.append(InventoryItem(name=name[:160], quantity=quantity, notes=resolved_notes[:500]))
    return copied, len(copied) - 1


def _primary_signature_mutation(character: CharacterSheet) -> str | None:
    for mut in (*character.physical_mutations, *character.mental_mutations):
        if not mut.is_defect and mut.name.strip():
            return mut.name.strip()
    return None


def _bump_campaign_stat(character: CharacterSheet, key: str, delta: int = 1) -> CharacterSheet:
    stats = default_campaign_stats()
    if isinstance(character.campaign_stats, dict):
        for k, v in character.campaign_stats.items():
            if isinstance(v, int):
                stats[k] = v
    stats[key] = max(0, int(stats.get(key, 0)) + int(delta))
    return character.model_copy(update={"campaign_stats": stats})


def _maybe_upgrade_salvage_to_relic(
    data: GameData,
    salvage: dict[str, Any],
    *,
    chance: float,
    rng: random.Random,
) -> dict[str, Any]:
    """Boost unidentified Ancient Relic discovery rate on ruins and trail caches without breaking curiosities."""
    if salvage.get("matched_item") or chance <= 0.0:
        return salvage
    if rng.random() >= chance:
        return salvage
    random_art = roll_random_artifact(data, rng=rng)
    upgraded = dict(salvage)
    upgraded["matched_item"] = random_art["item"]
    upgraded["condition"] = random_art["condition"]
    upgraded["mystery_image_url"] = random_art["mystery_image_url"]
    return upgraded


def _has_inventory_item(character: CharacterSheet, item_name: str) -> bool:
    needle = item_name.strip().lower()
    return any(
        entry.quantity > 0 and entry.name.strip().lower() == needle
        for entry in character.inventory
    )


def _has_antidote_item(character: CharacterSheet) -> bool:
    return any(
        entry.quantity > 0 and is_antidote_item_name(entry.name)
        for entry in character.inventory
    )


def _has_cur_in_item(character: CharacterSheet) -> bool:
    return any(
        entry.quantity > 0 and is_cur_in_item_name(entry.name)
        for entry in character.inventory
    )


def _store_salvage_in_inventory(
    inventory: list[InventoryItem],
    salvage: dict[str, Any],
    *,
    source_label: str = "Expedition salvage",
) -> tuple[list[InventoryItem], int, str | None]:
    """Store a cloaked Ancient Relic (if matched) or scrap salvage in inventory."""
    copied = [item.model_copy() for item in inventory]
    matched = salvage.get("matched_item")
    cond_info = salvage.get("condition") or {}
    cond = str(cond_info.get("condition") or "Fair")
    pct = int(cond_info.get("chance_of_functioning", 40))
    roll_val = salvage.get("roll")

    if isinstance(matched, dict):
        chart_label = str(matched.get("chart") or "A").strip().upper()
        artifact_id = str(matched.get("id") or "").strip()
        if roll_val is not None:
            relic_name = f"Unidentified Ancient Relic (Chart {chart_label}, d100={roll_val})"
        else:
            relic_name = f"Unidentified Ancient Relic (Chart {chart_label}, Vault)"
        item_notes = (
            f"{source_label} · Condition: {cond} ({pct}% works). "
            "Examine in Artifact Lab to identify."
        )
        copied.append(
            InventoryItem(
                name=relic_name[:160],
                quantity=1,
                notes=item_notes[:500],
                relic_artifact_id=artifact_id[:120],
                relic_condition=cond[:80],
                relic_chart=chart_label[:8],
            )
        )
        return copied, len(copied) - 1, relic_name

    scrap_name = str(salvage.get("description") or "Ancient Salvage Scrap").strip()[:160]
    if not scrap_name:
        scrap_name = "Ancient Salvage Scrap"
    roll_note = f"d100={roll_val}" if roll_val is not None else "curiosity"
    has_embedded_cond = "condition" in scrap_name.lower() or "broken" in scrap_name.lower()
    if has_embedded_cond:
        item_notes = f"{source_label} ({roll_note}). Appraise at Haven Outpost."
    else:
        item_notes = f"{source_label} ({roll_note}, Condition: {cond}). Appraise at Haven Outpost."
    copied.append(InventoryItem(name=scrap_name, quantity=1, notes=item_notes[:500]))
    return copied, len(copied) - 1, None


def _reveal_random_poi_hex(
    expedition: dict[str, Any],
    rng: random.Random,
    *,
    prefer_vault: bool = False,
) -> dict[str, Any] | None:
    """Reveal an unvisited / unscouted POI hex with a glowing rumor beacon on the sector map."""
    hexes = expedition.get("hexes", [])
    unscouted_pois = [
        h for h in hexes if h.get("poi") and h.get("poi") != "settlement" and not h.get("visited") and not h.get("scouted")
    ]
    unvisited_pois = [
        h for h in hexes if h.get("poi") and h.get("poi") != "settlement" and not h.get("visited") and not h.get("rumored")
    ]
    pool = unscouted_pois or unvisited_pois
    if not pool:
        return None
    if prefer_vault:
        vaults = [h for h in pool if h.get("poi") == "vault_objective"]
        if vaults:
            picked = vaults[0]
        else:
            picked = rng.choice(pool)
    else:
        picked = rng.choice(pool)
    picked["scouted"] = True
    picked["rumored"] = True
    return picked


def _attach_living_event_meta(
    event: dict[str, Any],
    *,
    target_hex: dict[str, Any] | None,
    character: CharacterSheet,
    expedition: dict[str, Any],
    meta_rng: random.Random,
    include_signature_choice: bool = True,
) -> dict[str, Any]:
    """Enrich any expedition event with scene artwork, landmark lore, weather, banter, and signature choices."""
    terrain = str(event.get("terrain") or (target_hex or {}).get("terrain") or "clear")
    poi = (target_hex or {}).get("poi") if isinstance(target_hex, dict) else None
    event_type = str(event.get("event_type") or "travel")
    vignette_id = event.get("vignette_id")

    if not event.get("scene_image"):
        event["scene_image"] = resolve_scene_image(
            terrain,
            poi=poi,
            event_type=event_type,
            vignette_id=str(vignette_id) if vignette_id else None,
        )
    if isinstance(target_hex, dict):
        event.setdefault("landmark_name", target_hex.get("landmark_name") or _terrain_label(terrain))
        event.setdefault("landmark_hook", target_hex.get("landmark_hook") or "")
    if isinstance(expedition.get("weather"), dict):
        event.setdefault("weather", copy.deepcopy(expedition["weather"]))

    if not event.get("companion_banter"):
        banter_ctx = (
            "alliance"
            if event_type == "alliance"
            else (
                "salvage"
                if event_type == "salvage"
                else ("camp" if event_type == "camp" else "travel")
            )
        )
        banter = generate_companion_banter(character, banter_ctx, terrain=terrain, rng=meta_rng)
        if banter:
            event["companion_banter"] = banter

    if (
        include_signature_choice
        and not event.get("resolved")
        and isinstance(event.get("choices"), list)
        and len(event["choices"]) > 0
    ):
        existing_ids = {str(c.get("id") or "") for c in event["choices"] if isinstance(c, dict)}
        if not any(cid in _SIGNATURE_CHOICE_IDS for cid in existing_ids):
            sig_choices = get_signature_field_choices(character, event_type, max_choices=1)
            for sc in sig_choices:
                if sc["id"] not in existing_ids:
                    event["choices"] = [sc, *event["choices"]]
    return event


def _build_vignette_event(
    character: CharacterSheet,
    *,
    day: int,
    watch: int,
    hex_coord: str,
    terrain: str,
    target_hex: dict[str, Any],
    expedition: dict[str, Any],
    meta_rng: random.Random,
) -> dict[str, Any]:
    """Construct an interactive weird 1978 Gamma World wasteland vignette event."""
    seen = list(expedition.get("seen_vignettes") or [])
    vig = pick_wasteland_vignette(terrain, seen_ids=seen, rng=meta_rng)
    if vig["id"] not in seen:
        seen.append(vig["id"])
    expedition["seen_vignettes"] = seen[-12:]

    terrain_lbl = _terrain_label(terrain)
    watch_label = WATCH_LABELS[watch]
    landmark = str(target_hex.get("landmark_name") or terrain_lbl)
    choices: list[dict[str, Any]] = [dict(c) for c in vig["choices"]]
    choices.append({"id": "dismiss", "label": "Leave It Behind", "style": "secondary"})

    event: dict[str, Any] = {
        "id": _event_id(meta_rng),
        "event_type": "vignette",
        "vignette_id": vig["id"],
        "title": vig["title"],
        "terrain": terrain,
        "terrain_label": terrain_lbl,
        "landmark_name": landmark,
        "landmark_hook": str(target_hex.get("landmark_hook") or ""),
        "scene_image": vig["scene_image"],
        "hex_coord": hex_coord,
        "day": day,
        "watch": watch,
        "watch_label": watch_label,
        "speaker": vig["speaker"],
        "speaker_role": vig["speaker_role"],
        "dialogue": vig["dialogue"],
        "flavor_line": vig["prose"],
        "mechanics_line": f"Wasteland Discovery at {landmark} ({hex_coord}) · Choose how {character.name or 'Explorer'} responds.",
        "lore_id": vig.get("lore_id"),
        "resolved": False,
        "choices": choices,
    }
    return _attach_living_event_meta(
        event,
        target_hex=target_hex,
        character=character,
        expedition=expedition,
        meta_rng=meta_rng,
    )


def _pick_weighted_terrain(
    rng: random.Random,
    weights: dict[str, int] | tuple[tuple[str, int], ...] | None = None,
) -> str:
    if isinstance(weights, dict) and weights:
        items: tuple[tuple[str, int], ...] = tuple((k, int(v)) for k, v in weights.items())
    elif weights:
        items = tuple(weights)
    else:
        items = _TERRAIN_WEIGHTS
    total = sum(weight for _, weight in items)
    roll = rng.randint(1, total)
    cursor = 0
    for terrain, weight in items:
        cursor += weight
        if roll <= cursor:
            return terrain
    return "clear"


def _infer_robot_archetype_stage(archetype: dict[str, Any]) -> int:
    name = str(archetype.get("name") or "").lower()
    if any(tok in name for tok in ("warbot", "death machine", "think tank", "cybernetic")):
        return 5
    if any(tok in name for tok in ("security", "defense", "attack")):
        return 4
    if any(tok in name for tok in ("medical", "supervisory", "engineering")):
        return 3
    if any(tok in name for tok in ("ecology", "cargo", "transport")):
        return 2
    return 1


def _estimate_single_creature_hp(creature: dict[str, Any]) -> int:
    """Estimate average single-individual HP for GM expedition level-setting."""
    import re

    stats = creature.get("stats") if isinstance(creature.get("stats"), dict) else {}
    raw_hd = str(stats.get("hit_dice") or "3").strip()
    fixed_match = re.search(r"(\d+)\s*(?:hit\s*points?|hp)", raw_hd, re.IGNORECASE)
    if fixed_match:
        return max(1, int(fixed_match.group(1)))
    range_match = re.match(r"^\s*(\d+)\s*[-–]\s*(\d+)", raw_hd)
    if range_match:
        avg_hd = (int(range_match.group(1)) + int(range_match.group(2))) / 2.0
        return max(3, int(round(avg_hd * 3.5)))
    num_match = re.match(r"^\s*(\d+)", raw_hd)
    if num_match:
        return max(3, int(round(int(num_match.group(1)) * 3.5)))
    return 14


def compute_party_power_budget(character: CharacterSheet) -> dict[str, Any]:
    """Compute a fair 1978 GM encounter budget for a solo explorer plus optional Companion Robot."""
    base_hp = max(12, int(character.max_hp))
    ac_bonus = max(0, min(9, 10 - int(character.armor_class))) * 3
    best_wc = max((int(w.weapon_class) for w in character.equipped_weapons), default=1)
    weapon_bonus = 15 if best_wc >= 10 else (8 if best_wc >= 7 else (4 if best_wc >= 4 else 0))
    non_defect_muts = sum(
        1
        for m in (*character.physical_mutations, *character.mental_mutations)
        if not m.is_defect
    )
    mutation_bonus = min(20, non_defect_muts * 4)

    robot, robot_name, _has_sensor, _has_med = _get_companion_info(character)
    companion_bonus = 0
    if robot is not None:
        comp_hp = max(0, int(robot.get("current_hp") or robot.get("hp") or 0))
        comp_screen = max(
            0,
            int(robot.get("energy_screen_hp") or robot.get("energy_screen_max_hp") or 0),
        )
        companion_bonus = int(round(comp_hp * 0.85 + comp_screen * 0.5 + 10))

    raw_power = base_hp + ac_bonus + weapon_bonus + mutation_bonus + companion_bonus
    wounded_scale = 0.85 if character.current_hp < (character.max_hp * 0.5) else 1.0
    effective_power = max(16, int(round(raw_power * wounded_scale)))

    max_total_hp = max(16, min(175, int(round(effective_power * 0.88))))
    max_single_hp = max(14, min(85, int(round(effective_power * 0.80))))
    max_pack_size = 3 if companion_bonus > 0 else 2

    if companion_bonus > 0:
        tier_label = f"Solo + {robot_name}" if robot_name else "Solo + Companion"
    elif effective_power >= 65:
        tier_label = "Seasoned Solo"
    else:
        tier_label = "Solo Scout"

    return {
        "effective_power": effective_power,
        "max_total_hp": max_total_hp,
        "max_single_hp": max_single_hp,
        "max_pack_size": max_pack_size,
        "has_companion": companion_bonus > 0,
        "tier_label": tier_label,
    }


def balance_expedition_encounter(
    data: GameData,
    character: CharacterSheet,
    terrain: str,
    enc: dict[str, Any],
    rng: random.Random,
) -> dict[str, Any]:
    """GM-scale an expedition creature encounter so solo explorers are challenged fairly."""
    creature = enc.get("creature")
    if not isinstance(creature, dict):
        return enc

    budget = compute_party_power_budget(character)
    max_single = budget["max_single_hp"]
    max_total = budget["max_total_hp"]
    adjusted = False

    selected_creature = dict(creature)
    enc_roll = copy.deepcopy(enc.get("encounter_roll") or roll_creature_encounter(selected_creature, rng=rng))
    est_single = _estimate_single_creature_hp(selected_creature)

    if est_single > max_single:
        adjusted = True
        eligible = [
            c for c in data.creatures if _estimate_single_creature_hp(c) <= max_single
        ]
        min_floor = max(4, int(max_single * 0.35))
        sweet_spot = [c for c in eligible if _estimate_single_creature_hp(c) >= min_floor]
        pool = sweet_spot or eligible or list(data.creatures)
        picked = dict(rng.choice(pool))
        picked["image"] = picked.get("image") or picked.get("image_url")
        selected_creature = picked
        enc_roll = roll_creature_encounter(selected_creature, rng=rng)
        est_single = _estimate_single_creature_hp(selected_creature)

    individuals = list(enc_roll.get("individuals") or [])
    if not individuals:
        individuals = [{"index": 1, "hp": max(4, min(est_single, max_single)), "rolls": []}]

    pack_cap = 4 if est_single <= 12 else int(budget["max_pack_size"])
    kept: list[dict[str, Any]] = []
    running_hp = 0

    for idx, ind in enumerate(individuals):
        ind_copy = copy.deepcopy(ind)
        hp_val = max(1, int(ind_copy.get("hp", est_single)))
        if idx == 0:
            if hp_val > max_single:
                ind_copy["hp"] = max_single
                hp_val = max_single
                adjusted = True
            ind_copy["index"] = 1
            kept.append(ind_copy)
            running_hp += hp_val
            continue
        if len(kept) >= pack_cap:
            adjusted = True
            break
        if running_hp + hp_val <= max_total:
            ind_copy["index"] = len(kept) + 1
            kept.append(ind_copy)
            running_hp += hp_val
        else:
            adjusted = True
            break

    if len(kept) < len(individuals):
        adjusted = True

    enc_roll["individuals"] = kept
    enc_roll["count"] = len(kept)
    enc_roll["total_hp"] = sum(int(i["hp"]) for i in kept)

    updated_enc = dict(enc)
    updated_enc["creature"] = selected_creature
    updated_enc["name"] = selected_creature["name"]
    updated_enc["encounter_roll"] = enc_roll
    updated_enc["gm_balance"] = {
        "balanced": True,
        "adjusted": adjusted,
        "tier_label": budget["tier_label"],
        "max_total_hp": max_total,
        "max_single_hp": max_single,
        "total_hp": enc_roll["total_hp"],
        "count": len(kept),
    }
    return updated_enc


def _roll_fallback_creature_encounter(
    data: GameData,
    terrain: str,
    rng: random.Random,
) -> dict[str, Any]:
    """Roll a terrain encounter, retrying to guarantee a creature for ambushes."""
    for _ in range(6):
        enc = roll_terrain_encounter(data, terrain, rng=rng)
        if enc.get("encounter_type") in ("creature", "android") and enc.get("creature"):
            return enc
    creature = dict(rng.choice(data.creatures))
    creature["image"] = creature["image_url"]
    return {
        "terrain": terrain,
        "terrain_label": _terrain_label(terrain),
        "roll": roll_dice(1, 20, rng=rng),
        "encounter_type": "creature",
        "name": creature["name"],
        "note": "",
        "creature": creature,
        "encounter_roll": roll_creature_encounter(creature, rng=rng),
        "alliance": None,
        "robot": None,
        "tribesmen": None,
    }


def _build_alliance_event(
    data: GameData,
    character: CharacterSheet,
    *,
    day: int,
    watch: int,
    hex_coord: str,
    terrain: str,
    rng: random.Random,
    alliance: dict[str, Any] | None = None,
) -> dict[str, Any]:
    alliances = (data.alliances or {}).get("alliances", []) if isinstance(data.alliances, dict) else []
    picked = dict(alliance) if isinstance(alliance, dict) else (dict(rng.choice(alliances)) if alliances else {
        "id": "healers",
        "name": "The Healers",
        "secret_sign": "Crossed palms over the heart",
        "attitude": "Compassionate toward wounded travelers",
    })
    ch_score = _clamp_attr(character.attributes.charisma)
    reaction = roll_reaction(
        data,
        charisma=ch_score,
        pc_type=character.character_type.value,
        npc_type="Humanoid",
        rng=rng,
    )
    standing_info = evaluate_alliance_standing(picked, character)
    faction_mod = int(standing_info.get("reaction_mod", 0))
    adjusted_roll = max(2, min(12, int(reaction.get("clamped_roll", 7)) + faction_mod))
    if adjusted_roll >= 9:
        attitude_band = "friendly"
    elif adjusted_roll <= 5:
        attitude_band = "hostile"
    else:
        attitude_band = "cautious"

    explorer_name = character.name or "Explorer"
    alliance_name = str(picked.get("name") or "Cryptic Alliance")
    is_healers = "healer" in alliance_name.lower()

    flavor_line = narrate_alliance_encounter(
        explorer_name,
        alliance_name,
        attitude_band,
        secret_sign=picked.get("secret_sign"),
        rng=rng,
    )
    envoy_name, emblem, dialogue_quote = pick_alliance_envoy_dialogue(picked, attitude_band, rng=rng)
    faction_reason = standing_info["reasons"][0] if standing_info.get("reasons") else ""
    faction_note = f" · Faction Standing ({standing_info['standing']}, {faction_mod:+d}): {faction_reason}" if faction_reason else ""
    mechanics_line = (
        f"Cryptic Alliance: {alliance_name} · Reaction 2d6={reaction['raw_roll']} "
        f"({reaction['total_modifier']:+d} CH, {faction_mod:+d} Faction) -> {attitude_band.title()}{faction_note}."
    )

    choices: list[dict[str, Any]] = []
    if attitude_band == "friendly" or is_healers:
        aid_label = (
            "Accept Healers Aid (2d6 HP & Cure Poison)"
            if is_healers
            else "Accept Alliance Aid (2d6 HP)"
        )
        choices.append({"id": "accept_aid", "label": aid_label, "style": "primary"})
    choices.append(
        {
            "id": "parley_alliance",
            "label": "Parley with Envoys (CH Roll · Standing, Trade & Aid)",
            "style": "primary" if attitude_band != "friendly" and not is_healers else "secondary",
        }
    )
    if attitude_band != "hostile":
        choices.append({"id": "trade_domars", "label": "Trade Salvage (+15-40 Domars)", "style": "secondary"})
        choices.append({"id": "slip_away", "label": "Slip Away Quietly", "style": "secondary"})
    else:
        choices.append({"id": "evade", "label": "Attempt Escape (DX Roll)", "style": "secondary"})

    return {
        "id": _event_id(rng),
        "event_type": "alliance",
        "title": f"Cryptic Alliance: {alliance_name}",
        "terrain": terrain,
        "terrain_label": _terrain_label(terrain),
        "scene_image": resolve_scene_image(terrain, event_type="alliance"),
        "hex_coord": hex_coord,
        "day": day,
        "watch": watch,
        "watch_label": WATCH_LABELS[watch],
        "speaker": envoy_name,
        "speaker_role": f"{emblem} {alliance_name} · {standing_info['standing']}",
        "dialogue": dialogue_quote,
        "emblem": emblem,
        "emblem_url": resolve_alliance_emblem_url(picked.get("id")),
        "faction_standing": standing_info,
        "flavor_line": flavor_line,
        "mechanics_line": mechanics_line,
        "resolved": False,
        "alliance": picked,
        "reaction": reaction,
        "attitude_band": attitude_band,
        "target_name": alliance_name,
        "choices": choices,
    }


def append_journal_entry(
    character: CharacterSheet,
    *,
    day: int,
    watch: int,
    hex_coord: str,
    terrain: str,
    event_type: str,
    title: str,
    flavor: str,
    mechanics: str = "",
) -> list[dict[str, Any]]:
    """Prepend a newest-first expedition journal entry, capped at 120 entries."""
    existing = copy.deepcopy(character.campaign_journal)
    entry: dict[str, Any] = {
        "id": f"jrnl-{uuid.uuid4().hex[:8]}",
        "day": int(day),
        "watch": int(watch),
        "watch_label": WATCH_LABELS.get(int(watch), "Morning"),
        "hex_coord": str(hex_coord),
        "terrain": str(terrain),
        "event_type": str(event_type),
        "title": str(title),
        "flavor": str(flavor),
        "mechanics": str(mechanics),
    }
    return [entry, *existing][:MAX_JOURNAL_ENTRIES]


def _compute_wilderness_radiation_intensity(
    base_intensity: int,
    character: CharacterSheet,
    expedition: dict[str, Any],
) -> tuple[int, str]:
    """Apply Pocket Radiation Detector, Med-Bay Rank 3, Glass Crater boon, and NG+ bonus."""
    intensity = int(base_intensity)
    notes: list[str] = []
    has_rad_detector = bool(extract_permanent_explorer_flags(character).get("has_rad_detector"))
    if has_rad_detector:
        intensity -= 1
        notes.append("Pocket Radiation Detector -1 Intensity")
    mods = get_active_campaign_modifiers(character)
    if mods["wilderness_rad_reduction"] > 0:
        intensity -= int(mods["wilderness_rad_reduction"])
        notes.append("Med-Bay Rank 3 -1 Intensity")
    difficulty = str(expedition.get("difficulty") or "").strip().lower()
    if mods["deadzone_rad_reduction"] > 0 and difficulty == "deadzone":
        intensity -= int(mods["deadzone_rad_reduction"])
        notes.append("Trinitite Isotope Charts -1 Intensity")
    rad_bonus = int(mods.get("rad_intensity_bonus") or 0)
    if rad_bonus > 0:
        intensity += rad_bonus
        notes.append(f"Fractured-Timeline NG+ +{rad_bonus} Intensity")
    clamped = max(3, min(18, intensity))
    suffix = f" ({', '.join(notes)})" if notes else ""
    return clamped, suffix


def generate_expedition_map(
    data: GameData,
    *,
    sector_name: str | None = None,
    seed: int | None = None,
    radius: int = 3,
    sensor_scout_bonus: bool = False,
    scout_radius_bonus: int = 0,
) -> dict[str, Any]:
    """Generate a deterministic axial hex-crawl sector map using all 7 canonical terrains."""
    if not isinstance(radius, int) or isinstance(radius, bool) or radius < 1 or radius > 6:
        raise ValueError(f"radius must be an integer between 1 and 6, got {radius!r}")

    available_terrains = (
        tuple((data.encounters or {}).get("terrain_table", {}).get("terrains", {}).keys())
        if isinstance(data.encounters, dict)
        else CANONICAL_TERRAINS
    )
    canonical = tuple(t for t in CANONICAL_TERRAINS if t in available_terrains) or CANONICAL_TERRAINS

    actual_seed = int(seed) if seed is not None else random.randint(1, 2**31 - 1)
    rng = random.Random(actual_seed)

    chosen_sector = (sector_name or "").strip() or rng.choice(SECTOR_NAMES)
    sector_profile = get_sector_profile(chosen_sector)
    sector_weights = sector_profile.get("terrain_weights") or _TERRAIN_WEIGHTS
    raw_rad_lo, raw_rad_hi = sector_profile.get("rad_range") or (6, 12)
    rad_lo = max(6, min(14, int(raw_rad_lo)))
    rad_hi = max(rad_lo, min(14, int(raw_rad_hi)))

    coords: list[tuple[int, int]] = []
    for r in range(-radius, radius + 1):
        for q in range(-radius, radius + 1):
            if hex_distance(0, 0, q, r) <= radius:
                coords.append((q, r))

    hex_by_coord: dict[tuple[int, int], dict[str, Any]] = {}
    scout_radius = min(3, (2 if sensor_scout_bonus else 1) + max(0, int(scout_radius_bonus)))

    for q, r in coords:
        is_origin = q == 0 and r == 0
        hex_by_coord[(q, r)] = {
            "q": q,
            "r": r,
            "terrain": "clear" if is_origin else "",
            "terrain_label": _terrain_label("clear") if is_origin else "",
            "poi": "settlement" if is_origin else None,
            "poi_label": "Haven Outpost" if is_origin else None,
            "visited": is_origin,
            "scouted": hex_distance(0, 0, q, r) <= scout_radius,
            "scavenged": False,
            "cleared": False,
            "hazard_intensity": None,
        }

    outer_ring = [c for c in coords if hex_distance(0, 0, c[0], c[1]) == radius]
    non_origin = [c for c in coords if c != (0, 0)]
    rng.shuffle(outer_ring)
    rng.shuffle(non_origin)

    claimed: set[tuple[int, int]] = {(0, 0)}

    def _claim_from(pool: list[tuple[int, int]]) -> tuple[int, int] | None:
        for coord in pool:
            if coord not in claimed:
                claimed.add(coord)
                return coord
        return None

    # 1. Vault objective on outer ring (distance == radius)
    vault_coord = _claim_from(outer_ring) or _claim_from(non_origin)
    if vault_coord is not None:
        h = hex_by_coord[vault_coord]
        h["terrain"] = "ruins"
        h["poi"] = "vault_objective"
        h["poi_label"] = rng.choice(_VAULT_OBJECTIVE_LABELS)

    # 2. 3-4 ruin caches (on ruins)
    ruin_cache_count = rng.randint(3, 4)
    for idx in range(ruin_cache_count):
        coord = _claim_from(non_origin)
        if coord is None:
            break
        h = hex_by_coord[coord]
        h["terrain"] = "ruins"
        h["poi"] = "ruin_cache"
        h["poi_label"] = _RUIN_CACHE_LABELS[idx % len(_RUIN_CACHE_LABELS)]

    # 3. 2-3 radiation hotspots (on radioactive_zones, hazard_intensity 6..14)
    rad_count = rng.randint(2, 3)
    for idx in range(rad_count):
        coord = _claim_from(non_origin)
        if coord is None:
            break
        h = hex_by_coord[coord]
        h["terrain"] = "radioactive_zones"
        h["poi"] = "rad_hotspot"
        h["poi_label"] = _RAD_HOTSPOT_LABELS[idx % len(_RAD_HOTSPOT_LABELS)]
        h["hazard_intensity"] = rng.randint(rad_lo, rad_hi)

    # 4. 2-3 Cryptic Alliance outposts
    alliance_count = rng.randint(2, 3)
    alliance_terrains = ("clear", "forest", "mountains", "desert", "ruins")
    for idx in range(alliance_count):
        coord = _claim_from(non_origin)
        if coord is None:
            break
        h = hex_by_coord[coord]
        h["terrain"] = rng.choice(alliance_terrains)
        h["poi"] = "alliance_outpost"
        h["poi_label"] = _ALLIANCE_OUTPOST_LABELS[idx % len(_ALLIANCE_OUTPOST_LABELS)]

    # 5. 1-2 Ancient Medical Bunkers
    bunker_count = rng.randint(1, 2)
    bunker_terrains = ("ruins", "mountains", "clear", "forest")
    for idx in range(bunker_count):
        coord = _claim_from(non_origin)
        if coord is None:
            break
        h = hex_by_coord[coord]
        h["terrain"] = rng.choice(bunker_terrains)
        h["poi"] = "medical_bunker"
        h["poi_label"] = _MEDICAL_BUNKER_LABELS[idx % len(_MEDICAL_BUNKER_LABELS)]

    # Ensure every canonical terrain appears at least once on the map.
    unassigned = [c for c in non_origin if not hex_by_coord[c]["terrain"]]
    present_terrains = {h["terrain"] for h in hex_by_coord.values() if h["terrain"]}
    missing_terrains = [t for t in canonical if t not in present_terrains]

    for terrain in missing_terrains:
        if not unassigned:
            break
        coord = unassigned.pop(0)
        hex_by_coord[coord]["terrain"] = terrain

    for coord in unassigned:
        hex_by_coord[coord]["terrain"] = _pick_weighted_terrain(rng, sector_weights)

    hexes: list[dict[str, Any]] = []
    for coord in coords:
        entry = hex_by_coord[coord]
        entry["terrain_label"] = _terrain_label(entry["terrain"])
        hexes.append(entry)

    raw_map = {
        "sector_name": chosen_sector,
        "sector_id": sector_profile["id"],
        "difficulty": sector_profile["difficulty"],
        "seed": actual_seed,
        "radius": radius,
        "day": 1,
        "watch": 1,
        "watch_label": WATCH_LABELS[1],
        "current_q": 0,
        "current_r": 0,
        "steps_taken": 0,
        "objective_completed": False,
        "pending_event": None,
        "hexes": hexes,
    }
    return enrich_expedition_map(raw_map, actual_seed)


def start_expedition(
    data: GameData,
    character: CharacterSheet,
    *,
    sector_name: str | None = None,
    force_replace: bool = False,
    seed: int | None = None,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Launch a new wasteland hex-crawl expedition for an explorer."""
    if is_explorer_in_stasis(character):
        raise ValueError(
            "Explorer is suspended in a Stasis Chamber. Exit stasis at the medical bay before launching an expedition."
        )
    if isinstance(character.expedition_state, dict) and not force_replace:
        raise ExpeditionAlreadyActiveError(
            "An expedition is already active. Return to Haven or pass force_replace=true to abandon it."
        )

    if seed is not None:
        map_seed = int(seed)
        generator = rng if rng is not None else random.Random(map_seed)
    else:
        generator = _resolve_rng(rng)
        map_seed = generator.randint(1, 2**31 - 1)

    working_base = ensure_active_campaign_for_expedition(
        character,
        rng=random.Random(int(map_seed) ^ 0xCA742471),
    )

    robot_obj, robot_name, has_sensor_targeting, _has_med_patch = _get_companion_info(working_base)
    camp_mods = get_active_campaign_modifiers(working_base)
    recon_bonus = int(camp_mods["starting_recon_radius_bonus"])
    installed_mods = (
        set(compute_companion_bond_info(robot_obj)["installed_modules"])
        if robot_obj is not None
        else set()
    )
    has_sensor_mast = "sensor-mast" in installed_mods
    if has_sensor_mast:
        recon_bonus += 1
    active_vehicle = get_active_vehicle(working_base)
    if active_vehicle is not None:
        active_vehicle["shield_hp"] = int(active_vehicle["max_shield_hp"])
        working_base = sync_vehicle_into_character(working_base, active_vehicle)
        if active_vehicle["status"] == "operational":
            recon_bonus += int(active_vehicle.get("recon_bonus") or 0)
    expedition = generate_expedition_map(
        data,
        sector_name=sector_name,
        seed=map_seed,
        radius=3,
        sensor_scout_bonus=has_sensor_targeting,
        scout_radius_bonus=recon_bonus,
    )
    expedition["expedition_id"] = f"exp-{uuid.uuid4().hex[:12]}"
    expedition["resolved_combat_ids"] = []
    expedition["resolved_encounter_ids"] = []
    expedition["active_vehicle"] = copy.deepcopy(active_vehicle)
    expedition["sprint_reachable_hexes"] = compute_reachable_sprint_hexes(
        active_vehicle, expedition
    )

    meta_rng = random.Random(int(map_seed) ^ 0x114477AA)
    frontier_view = get_frontier_memory_view(working_base)
    sector_id = str(expedition.get("sector_id") or "")
    sector_mem = frontier_view["sectors"].get(sector_id)
    expedition["frontier_memory_snapshot"] = copy.deepcopy(sector_mem) if isinstance(sector_mem, dict) else None

    returning_deploys = int(sector_mem.get("times_deployed") or 0) if isinstance(sector_mem, dict) else 0
    memory_reveal_count = min(2, returning_deploys) if returning_deploys >= 1 else 0
    extra_poi_count = memory_reveal_count + int(camp_mods["bonus_deploy_pois"])
    revealed_intel_names: list[str] = []
    for _ in range(extra_poi_count):
        revealed_hex = _reveal_random_poi_hex(expedition, meta_rng, prefer_vault=False)
        if revealed_hex is None:
            break
        revealed_intel_names.append(
            str(revealed_hex.get("landmark_name") or revealed_hex.get("poi_label") or "POI")
        )

    active_clock_threats: list[str] = []
    for clock in get_faction_clocks_view(working_base):
        if clock["status"] == "completed" and sector_id in clock["target_sectors"]:
            active_clock_threats.append(str(clock["label"]))
    expedition["active_clock_threats"] = active_clock_threats

    sector_nemesis = get_nemesis_in_sector(working_base, sector_id)
    expedition["active_sector_nemesis"] = (
        copy.deepcopy(sector_nemesis) if isinstance(sector_nemesis, dict) else None
    )
    expedition["nemesis_clashed_this_run"] = False

    explorer_name = working_base.name or "Explorer"
    flavor_line = narrate_expedition_start(
        explorer_name,
        expedition["sector_name"],
        robot_name=robot_name,
        species=working_base.base_animal_species,
        signature_mutation=_primary_signature_mutation(working_base),
        rng=generator,
    )
    if returning_deploys >= 1:
        flavor_line = (
            f"{flavor_line} Your previous trail notes from {expedition['sector_name']} "
            f"(deployment #{returning_deploys + 1}) surface key waypoints across the sector."
        )
    if recon_bonus > 0:
        eff_radius = min(3, (2 if has_sensor_targeting else 1) + recon_bonus)
        if has_sensor_mast and robot_name:
            scout_note = f"{robot_name}'s Sensor Mast recon sweeps a {eff_radius}-hex ring around Haven."
        else:
            scout_note = f"Watchtower Rank 3 recon sweeps a {eff_radius}-hex ring around Haven."
    elif has_sensor_targeting and robot_name:
        scout_note = f"{robot_name} sensor sweep reveals 2-hex ring."
    else:
        scout_note = "Adjacent hexes scouted around Haven Outpost."
    intel_note = (
        f" · Recon revealed {len(revealed_intel_names)} POI(s): {', '.join(revealed_intel_names)}"
        if revealed_intel_names
        else ""
    )
    threat_note = (
        f" · Active Faction Threat: {', '.join(active_clock_threats)}"
        if active_clock_threats
        else ""
    )
    nemesis_note = ""
    if isinstance(sector_nemesis, dict):
        nemesis_note = (
            f" · Rival Crew Sighted: {sector_nemesis['display_name']} "
            f"({sector_nemesis['grudge_label']}, {sector_nemesis['bounty_domars']}D bounty)"
        )
        flavor_line = (
            f"{flavor_line} Scouts warn {sector_nemesis['display_name']} are prowling this sector."
        )
    vehicle_note = ""
    if active_vehicle is not None:
        v_recon = (
            f", +{active_vehicle['recon_bonus']} aerial recon"
            if active_vehicle["status"] == "operational" and int(active_vehicle.get("recon_bonus") or 0) > 0
            else ""
        )
        vehicle_note = (
            f" · Deployed Rig: {active_vehicle['name']} "
            f"(Fuel {active_vehicle['fuel']}/{active_vehicle['max_fuel']}, "
            f"Shields {active_vehicle['shield_hp']}/{active_vehicle['max_shield_hp']}{v_recon})"
        )
        flavor_line = f"{flavor_line} Rolling out aboard the {active_vehicle['name']}."
    mechanics_line = (
        f"Expedition launched in {expedition['sector_name']} (Seed {map_seed}) · "
        f"{len(expedition['hexes'])} sector hexes · {scout_note}{intel_note}{threat_note}{nemesis_note}{vehicle_note}"
    )

    origin_hex = _find_hex(expedition, 0, 0)
    origin_campaign = get_active_campaign(working_base)
    origin_haven_tier = int(
        ((origin_campaign or {}).get("haven_prosperity") or {}).get("tier", 0)
    )
    origin_haven_scene = resolve_haven_scene_image(origin_haven_tier)
    if origin_hex is not None:
        origin_hex["scene_image"] = origin_haven_scene
    event: dict[str, Any] = {
        "id": _event_id(generator),
        "event_type": "settlement",
        "title": f"Expedition Launched: {expedition['sector_name']}",
        "terrain": "clear",
        "terrain_label": _terrain_label("clear"),
        "scene_image": origin_haven_scene,
        "hex_coord": format_hex_coord(0, 0),
        "day": 1,
        "watch": 1,
        "watch_label": WATCH_LABELS[1],
        "flavor_line": flavor_line,
        "mechanics_line": mechanics_line,
        "resolved": True,
        "choices": [],
    }
    event = _attach_living_event_meta(
        event,
        target_hex=origin_hex,
        character=working_base,
        expedition=expedition,
        meta_rng=meta_rng,
        include_signature_choice=False,
    )
    expedition["pending_event"] = copy.deepcopy(event)

    updated_journal = append_journal_entry(
        working_base,
        day=1,
        watch=1,
        hex_coord=format_hex_coord(0, 0),
        terrain="clear",
        event_type="settlement",
        title=event["title"],
        flavor=flavor_line,
        mechanics=mechanics_line,
    )
    updated_character = working_base.model_copy(
        deep=True,
        update={
            "expedition_state": expedition,
            "campaign_journal": updated_journal,
        },
    )
    return (
        {
            "expedition": expedition,
            "event": event,
            "flavor_line": flavor_line,
            "field_abilities": get_available_field_abilities(updated_character, expedition),
        },
        updated_character,
    )


def start_rescue_expedition(
    data: GameData,
    rescuer: CharacterSheet,
    beacon: dict[str, Any],
    *,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Launch an emergency rescue expedition targeting a fallen explorer's exact sector & hex."""
    sector_name = str(beacon["sector_name"])
    map_seed = int(beacon["seed"])
    start_res, updated_char = start_expedition(
        data,
        rescuer,
        sector_name=sector_name,
        seed=map_seed,
        rng=rng,
    )
    expedition = copy.deepcopy(start_res["expedition"])
    target_q = int(beacon.get("target_q", 1))
    target_r = int(beacon.get("target_r", 0))
    target_hex = _find_hex(expedition, target_q, target_r)
    if target_hex is None:
        target_q, target_r = 1, 0
        target_hex = _find_hex(expedition, target_q, target_r)

    fallen_name = str(beacon.get("fallen_char_name") or "Fallen Explorer")
    if target_hex is not None:
        target_hex["poi"] = "distress_beacon"
        target_hex["poi_label"] = f"SOS: {fallen_name}"
        target_hex["scouted"] = True
        target_hex["rumored"] = True
        target_hex["cleared"] = False

    rescue_mission: dict[str, Any] = {
        "beacon_id": str(beacon["beacon_id"]),
        "fallen_char_id": str(beacon["fallen_char_id"]),
        "fallen_char_name": fallen_name,
        "fallen_portrait_url": beacon.get("fallen_portrait_url"),
        "target_q": target_q,
        "target_r": target_r,
        "threat_creature_slug": str(beacon.get("threat_creature_slug") or "badder"),
        "threat_creature_name": str(beacon.get("threat_creature_name") or "Wasteland Predator"),
        "completed": False,
    }
    expedition["rescue_mission"] = rescue_mission

    hex_coord = format_hex_coord(target_q, target_r)
    event = copy.deepcopy(start_res["event"])
    event["title"] = f"Emergency Rescue Operation: {fallen_name}"
    event["flavor_line"] = (
        f"Broken Spindle's flare siren echoes as {updated_char.name or 'Explorer'} deploys into "
        f"{sector_name} on a mercy run for {fallen_name}. Their SOS transponder pulses steady at {hex_coord}."
    )
    event["mechanics_line"] = (
        f"Emergency Rescue Operation (Seed {map_seed}) · Target SOS hex {hex_coord} revealed on map · "
        f"Threat: {rescue_mission['threat_creature_name']}. Reach {hex_coord} to extract {fallen_name}!"
    )
    event["scene_image"] = HOMECOMING_EVAC_SCENE_IMAGE
    event["is_rescue_mission"] = True
    expedition["pending_event"] = copy.deepcopy(event)

    journal = copy.deepcopy(updated_char.campaign_journal or [])
    if journal:
        journal[0]["title"] = event["title"]
        journal[0]["flavor"] = event["flavor_line"]
        journal[0]["mechanics"] = event["mechanics_line"]

    updated_char = updated_char.model_copy(
        deep=True,
        update={
            "expedition_state": expedition,
            "campaign_journal": journal,
        },
    )
    return (
        {
            "expedition": expedition,
            "event": event,
            "flavor_line": event["flavor_line"],
            "rescue_mission": copy.deepcopy(rescue_mission),
        },
        updated_char,
    )


def travel_to_hex(
    data: GameData,
    character: CharacterSheet,
    target_q: int,
    target_r: int,
    *,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Travel to an adjacent hex, advance the watch, reveal fog, and roll an event."""
    if not isinstance(character.expedition_state, dict):
        raise ValueError("Character does not have an active expedition. Start one first.")
    if is_explorer_in_stasis(character):
        raise ValueError(
            "Explorer is suspended in a Stasis Chamber. Exit stasis at the medical bay before traveling."
        )
    if is_explorer_fallen(character):
        raise ValueError(
            "Explorer is fallen (0 HP or fatal affliction). "
            "Stabilize in the Medical Bay or End Expedition first."
        )

    generator = _resolve_rng(rng)
    expedition = ensure_expedition_living_fields(copy.deepcopy(character.expedition_state))
    if is_vault_delve_active(expedition):
        raise ValueError(
            "You are inside an Ancient Vault delve. Complete the room, extract safely, or resolve the active encounter first."
        )
    blocking = has_blocking_encounter(expedition)
    if blocking is not None:
        title = str(blocking.get("title") or "the active encounter")
        raise ValueError(
            f"Resolve {title} (Fight, Parley, or Evade) before marching to another hex."
        )
    cur_q = int(expedition.get("current_q", 0))
    cur_r = int(expedition.get("current_r", 0))

    target_hex = _find_hex(expedition, target_q, target_r)
    if target_hex is None:
        raise ValueError(f"Target hex ({target_q}, {target_r}) does not exist on this sector map.")

    active_vehicle = get_active_vehicle(character, expedition=expedition)
    dist = hex_distance(cur_q, cur_r, target_q, target_r)
    if dist == 2:
        sprint_ok, sprint_reason = can_vehicle_sprint_to_hex(
            active_vehicle, expedition, cur_q, cur_r, target_q, target_r
        )
        if not sprint_ok:
            raise ValueError(
                f"Target hex ({target_q}, {target_r}) is distance 2 from ({cur_q}, {cur_r}); "
                f"cannot sprint: {sprint_reason}"
            )
    elif dist > 1:
        raise ValueError(
            f"Target hex ({target_q}, {target_r}) is distance {dist} from ({cur_q}, {cur_r}); "
            "only adjacent hexes (distance <= 1) can be entered."
        )

    working_char = character.model_copy(deep=True)
    explorer_name = working_char.name or "Explorer"
    _robot, robot_name, has_sensor_targeting, _has_med_patch = _get_companion_info(working_char)

    day = int(expedition.get("day", 1))
    watch = int(expedition.get("watch", 1)) + 1
    manifested_mutations: list[dict[str, Any]] = []
    expired_poisons: list[dict[str, Any]] = []
    if watch > 6:
        watch = 1
        day += 1
        tick_res, working_char = tick_survival_day(data, working_char, days=1, rng=generator)
        manifested_mutations = list(tick_res.get("manifested_mutations") or [])
        expired_poisons = list(tick_res.get("expired_poisons") or [])

    watch_label = WATCH_LABELS[watch]
    expedition["day"] = day
    expedition["watch"] = watch
    expedition["watch_label"] = watch_label
    expedition["current_q"] = target_q
    expedition["current_r"] = target_r
    expedition["steps_taken"] = int(expedition.get("steps_taken", 0)) + 1

    visited_path = list(expedition.get("visited_path") or [[0, 0]])
    if not visited_path or visited_path[-1] != [target_q, target_r]:
        visited_path.append([target_q, target_r])
    expedition["visited_path"] = visited_path[-40:]

    target_hex["visited"] = True
    target_hex["scouted"] = True
    target_hex["rumored"] = False
    _reveal_around(expedition, target_q, target_r, 2 if has_sensor_targeting else 1)

    terrain = str(target_hex.get("terrain") or "clear")
    terrain_lbl = _terrain_label(terrain)
    poi = target_hex.get("poi")
    poi_label = str(target_hex.get("poi_label") or "").strip()
    hex_coord = format_hex_coord(target_q, target_r)

    if is_explorer_fallen(working_char):
        fallen_event_type = "poison" if expired_poisons else "survival_fallen"
        flavor_line = (
            f"As the watch turns over {terrain_lbl}, the fatal affliction coursing through "
            f"{explorer_name}'s body takes hold. Further travel stops here until stabilized "
            "or evacuated to Haven Outpost."
        )
        mechanics_line = (
            f"Fatal affliction struck at watch rollover on Day {day} ({watch_label}); "
            f"{explorer_name} collapsed to {working_char.current_hp}/{working_char.max_hp} HP. "
            "No encounter or salvage resolved. Stabilize or evacuate to Haven."
        )
        if manifested_mutations:
            mut_names = ", ".join(str(m.get("name", "")) for m in manifested_mutations)
            mechanics_line = f"{mechanics_line} Manifested mutation(s): {mut_names}!"
        fallen_event: dict[str, Any] = {
            "id": _event_id(generator),
            "event_type": fallen_event_type,
            "title": "Fallen in the Wasteland",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "scene_image": HOMECOMING_EVAC_SCENE_IMAGE,
            "landmark_name": target_hex.get("landmark_name") or terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": flavor_line,
            "mechanics_line": mechanics_line,
            "resolved": True,
            "expired_poisons": expired_poisons,
            "choices": [],
        }
        expedition["pending_event"] = copy.deepcopy(fallen_event)
        updated_journal = append_journal_entry(
            working_char,
            day=day,
            watch=watch,
            hex_coord=hex_coord,
            terrain=terrain,
            event_type=fallen_event_type,
            title=fallen_event["title"],
            flavor=flavor_line,
            mechanics=mechanics_line,
        )
        if manifested_mutations:
            for mut in manifested_mutations:
                mut_flavor = narrate_mutation_manifest(
                    explorer_name,
                    str(mut.get("name") or "Unknown Mutation"),
                    str(mut.get("category") or "physical"),
                    is_defect=bool(mut.get("is_defect", False)),
                    rng=generator,
                )
                updated_journal = append_journal_entry(
                    working_char.model_copy(update={"campaign_journal": updated_journal}),
                    day=day,
                    watch=watch,
                    hex_coord=hex_coord,
                    terrain=terrain,
                    event_type="mutation",
                    title=f"Mutation Manifested: {mut.get('name', 'Mutation')}",
                    flavor=mut_flavor,
                    mechanics=f"New {mut.get('category', 'physical')} mutation permanently manifested.",
                )
        updated_character = refresh_explorer_titles(
            working_char.model_copy(
                deep=True,
                update={
                    "expedition_state": expedition,
                    "campaign_journal": updated_journal,
                },
            )
        )
        return (
            {
                "expedition": expedition,
                "event": fallen_event,
                "manifested_mutations": manifested_mutations,
            },
            updated_character,
        )

    meta_rng = random.Random(
        hash((int(expedition.get("seed") or 1978), day, watch, target_q, target_r, expedition["steps_taken"]))
    )
    if watch in (1, 3, 5) or not isinstance(expedition.get("weather"), dict):
        expedition["weather"] = roll_sector_weather(terrain, watch, rng=meta_rng)

    weather_id = str((expedition.get("weather") or {}).get("id") or "") or None
    vehicle_step: dict[str, Any] | None = None
    vehicle_notes: list[str] = []
    vehicle_rad_sealed = False
    if isinstance(active_vehicle, dict):
        updated_veh, vehicle_step = apply_vehicle_travel_step(
            active_vehicle,
            distance=dist,
            target_terrain=terrain,
            weather_id=weather_id,
            watch=watch,
            rng=generator,
        )
        active_vehicle = updated_veh
        expedition["active_vehicle"] = copy.deepcopy(updated_veh)
        working_char = sync_vehicle_into_character(
            working_char, updated_veh, expedition=expedition
        )
        expedition["sprint_reachable_hexes"] = compute_reachable_sprint_hexes(
            updated_veh, expedition
        )
        vehicle_rad_sealed = (
            updated_veh["status"] == "operational" and bool(updated_veh.get("rad_sealed"))
        )
        if dist == 2:
            vehicle_notes.append(f"{updated_veh['name']} 2-hex sprint")
        if int(vehicle_step.get("fuel_spent") or 0) > 0:
            vehicle_notes.append(
                f"Fuel -{vehicle_step['fuel_spent']} ({updated_veh['fuel']}/{updated_veh['max_fuel']})"
            )
        if int(vehicle_step.get("solar_gained") or 0) > 0:
            vehicle_notes.append(
                f"Solar +{vehicle_step['solar_gained']} ({updated_veh['fuel']}/{updated_veh['max_fuel']})"
            )
        if vehicle_step.get("broke_down"):
            vehicle_notes.append(
                f"BREAKDOWN! {updated_veh['name']} stalled (Hull {updated_veh['hull_hp']}/{updated_veh['max_hull_hp']}) "
                "— use Field Jury-Rig Repair to restart"
            )
    explorer_species = working_char.base_animal_species
    explorer_sig_mut = _primary_signature_mutation(working_char)

    event: dict[str, Any]
    rm = expedition.get("rescue_mission")
    is_rescue_target = (
        isinstance(rm, dict)
        and not bool(rm.get("completed"))
        and target_q == int(rm.get("target_q", 999))
        and target_r == int(rm.get("target_r", 999))
    )

    if is_rescue_target:
        assert isinstance(rm, dict)
        threat_slug = str(rm.get("threat_creature_slug") or "badder")
        threat_name = str(rm.get("threat_creature_name") or "Wasteland Predator")
        fallen_name = str(rm.get("fallen_char_name") or "Fallen Explorer")
        flavor_line = (
            f"An amber distress flare gutters above {terrain_lbl} as {explorer_name} spots "
            f"{fallen_name}'s battered survival pod. {threat_name} circles the perimeter!"
        )
        event = {
            "id": _event_id(generator),
            "event_type": "rescue_beacon",
            "title": f"SOS Distress Beacon: {fallen_name}",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "scene_image": HOMECOMING_EVAC_SCENE_IMAGE,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "creature_slug": threat_slug,
            "creature_name": threat_name,
            "target_name": threat_name,
            "is_rescue_encounter": True,
            "beacon_id": str(rm["beacon_id"]),
            "fallen_char_id": str(rm["fallen_char_id"]),
            "fallen_char_name": fallen_name,
            "fallen_portrait_url": rm.get("fallen_portrait_url"),
            "flavor_line": flavor_line,
            "mechanics_line": (
                f"Emergency Rescue Operation for {fallen_name} ({hex_coord})! "
                "Drive off the threat in the Combat Arena, attempt Emergency Field Extraction "
                "(Medi-Kit or Medical/Recon Bot auto-pass, else 2d6 + max(DX, IN) >= 8), or regroup."
            ),
            "resolved": False,
            "choices": [
                {
                    "id": "fight_arena",
                    "label": "⚔ Drive Off Threat & Extract Survivor (Combat Arena)",
                    "style": "danger",
                },
                {
                    "id": "rescue_triage",
                    "label": "✚ Emergency Field Extraction (Medi-Kit / Medical Bot Auto-Pass or DX/IN Check)",
                    "style": "primary",
                },
                {
                    "id": "evade",
                    "label": "Hold Back & Regroup",
                    "style": "secondary",
                },
            ],
        }
    elif poi == "vault_objective" and not target_hex.get("cleared"):
        preview = preview_vault_installation(
            sector_id=str(expedition.get("sector_id") or ""),
            sector_name=str(expedition.get("sector_name") or ""),
            seed=int(expedition.get("seed") or 1978),
            q=target_q,
            r=target_r,
            data=data,
        )
        flavor_line = narrate_hex_travel(
            explorer_name,
            terrain,
            watch_label,
            poi_kind="vault_objective",
            robot_name=robot_name,
            species=explorer_species,
            signature_mutation=explorer_sig_mut,
            weather_id=weather_id,
            rng=generator,
        )
        faction_note = f" · Held by {preview['faction_name']}" if preview.get("faction_name") else ""
        event = {
            "id": _event_id(generator),
            "event_type": "vault_objective",
            "title": f"{preview['title']} ({preview['operational_state_label']})",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "installation_title": preview["title"],
            "operational_state": preview["operational_state"],
            "operational_state_label": preview["operational_state_label"],
            "operational_state_summary": preview["operational_state_summary"],
            "security_stage": preview["security_stage"],
            "faction_name": preview.get("faction_name"),
            "flavor_line": f"{flavor_line} {preview['operational_state_summary']}",
            "mechanics_line": (
                f"Tomb of the Ancients located ({poi_label or 'Ancient Vault Objective'}): "
                f"{preview['title']} · {preview['operational_state_label']} "
                f"(Stage {preview['security_stage']} I.D.){faction_note}. "
                "Enter the 4-room delve for Pre-Cataclysm loot and a guaranteed Chart B/C Core Relic!"
            ),
            "resolved": False,
            "choices": [
                {
                    "id": "enter_vault_delve",
                    "label": "⚡ Enter Tomb of the Ancients (4-Room Delve)",
                    "style": "primary",
                },
                {"id": "dismiss", "label": "Hold Back", "style": "secondary"},
            ],
        }
    elif poi == "medical_bunker" and not target_hex.get("cleared"):
        flavor_line = narrate_hex_travel(
            explorer_name,
            terrain,
            watch_label,
            poi_kind="medical_bunker",
            robot_name=robot_name,
            rng=generator,
        )
        event = {
            "id": _event_id(generator),
            "event_type": "medical_bunker",
            "title": poi_label or "Ancient Medical Bunker",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": flavor_line,
            "mechanics_line": (
                "Intact Ancient clinical bunker found. Enter the Rejuv-Chamber for full heal & cure, "
                "or scavenge medical supplies."
            ),
            "resolved": False,
            "choices": [
                {
                    "id": "use_rejuv_bay",
                    "label": "Enter Rejuv-Chamber (Full Heal & Cure)",
                    "style": "primary",
                },
                {
                    "id": "scavenge_bunker",
                    "label": "Scavenge Medical Supplies",
                    "style": "secondary",
                },
            ],
        }
    elif poi == "settlement":
        flavor_line = narrate_hex_travel(
            explorer_name,
            terrain,
            watch_label,
            poi_kind="settlement",
            robot_name=robot_name,
            rng=generator,
        )
        haven_campaign = get_active_campaign(working_char)
        haven_tier = int(
            ((haven_campaign or {}).get("haven_prosperity") or {}).get("tier", 0)
        )
        event = {
            "id": _event_id(generator),
            "event_type": "settlement",
            "title": poi_label or "Haven Outpost",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "scene_image": resolve_haven_scene_image(haven_tier),
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": flavor_line,
            "mechanics_line": (
                "Safe settlement perimeter. Camp here for 2d6 HP recovery with 0% ambush chance."
            ),
            "resolved": True,
            "choices": [],
        }
    elif poi == "rad_hotspot" or (terrain == "radioactive_zones" and generator.random() < 0.55):
        raw_intensity = int(target_hex.get("hazard_intensity") or generator.randint(5, 11))
        intensity, detector_note = _compute_wilderness_radiation_intensity(
            raw_intensity, working_char, expedition
        )
        if vehicle_rad_sealed and isinstance(active_vehicle, dict):
            veh_name = active_vehicle["name"]
            rad_res = {
                "outcome": "sealed",
                "intensity": intensity,
                "damage_taken": 0,
                "blocked_by_vehicle": True,
                "summary": (
                    f"Sealed hull on {veh_name} blocked Intensity {intensity} radiation completely "
                    "(0 damage, no radiation roll)."
                ),
            }
            flavor_line = (
                f"Geiger needles spike outside the viewport, yet {veh_name}'s hermetically sealed "
                f"cabin keeps {explorer_name} untouched through the {poi_label or 'radioactive zone'}."
            )
            event = {
                "id": _event_id(generator),
                "event_type": "radiation",
                "title": f"{poi_label or 'Radiation Surge'} Sealed ({veh_name})",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "flavor_line": flavor_line,
                "mechanics_line": f"{rad_res['summary']}{detector_note}",
                "resolved": False,
                "sealed_by_vehicle": True,
                "radiation_result": rad_res,
                "choices": [
                    {"id": "dismiss", "label": "Continue Through Fallout", "style": "secondary"},
                ],
            }
        else:
            rad_res, working_char = apply_radiation_exposure(
                data,
                working_char,
                intensity=intensity,
                source=poi_label or "Radioactive Zone",
                rng=generator,
            )
            flavor_outcome = "defect" if rad_res["outcome"] == "mutational_defect" else rad_res["outcome"]
            rolled_mut = rad_res.get("rolled_mutation")
            flavor_line = narrate_radiation_event(
                explorer_name,
                intensity,
                flavor_outcome,
                damage=int(rad_res.get("damage_taken") or 0),
                mutation_name=rolled_mut.get("name") if isinstance(rolled_mut, dict) else None,
                is_defect=bool(rolled_mut.get("is_defect")) if isinstance(rolled_mut, dict) else False,
                blocked_by_serum=bool(rad_res.get("blocked_by_serum", False)),
                rng=generator,
            )
            event = {
                "id": _event_id(generator),
                "event_type": "radiation",
                "title": f"{poi_label or 'Radiation Surge'} (Intensity {intensity})",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "flavor_line": flavor_line,
                "mechanics_line": f"{rad_res['summary']}{detector_note}",
                "resolved": False,
                "radiation_result": rad_res,
                "choices": [
                    {"id": "dismiss", "label": "Continue Through Fallout", "style": "secondary"},
                ],
            }
    elif poi == "ruin_cache" and not target_hex.get("scavenged"):
        salvage = roll_salvage(rng=generator, data=data)
        target_hex["scavenged"] = True
        matched_item = salvage.get("matched_item")
        pouch_domars = (
            None
            if matched_item
            else parse_salvage_domar_pouch(str(salvage.get("description") or ""), rng=meta_rng)
        )
        if pouch_domars is not None:
            working_char = working_char.model_copy(
                update={"domars": working_char.domars + pouch_domars}
            )
            working_char = _bump_campaign_stat(working_char, "domars_earned", pouch_domars)
            flavor_line = narrate_scavenge(
                explorer_name,
                terrain,
                "domars",
                domars=pouch_domars,
                robot_name=robot_name,
                rng=generator,
            )
            event = {
                "id": _event_id(generator),
                "event_type": "salvage",
                "title": f"{poi_label or 'Ancient Ruin Cache'}: +{pouch_domars} Domars",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "flavor_line": flavor_line,
                "mechanics_line": (
                    f"Opened a salvaged leather domar pouch (d100={salvage['roll']}) holding "
                    f"+{pouch_domars} Domars (Total: {working_char.domars})."
                ),
                "resolved": True,
                "domars_found": pouch_domars,
                "choices": [],
            }
        else:
            salvage = _maybe_upgrade_salvage_to_relic(data, salvage, chance=0.35, rng=meta_rng)
            matched_item = salvage.get("matched_item")
            updated_inv, inv_idx, relic_name = _store_salvage_in_inventory(
                working_char.inventory,
                salvage,
                source_label="Ruin cache salvage",
            )
            working_char = working_char.model_copy(update={"inventory": updated_inv})
            cond_label = str(salvage["condition"]["condition"])
            display_label = relic_name or str(salvage.get("description") or "Ancient salvage")
            flavor_line = narrate_scavenge(
                explorer_name,
                terrain,
                "relic" if matched_item else "supplies",
                item_label=display_label,
                robot_name=robot_name,
                rng=generator,
            )
            choices: list[dict[str, str]] = []
            if matched_item:
                choices.append(
                    {
                        "id": "examine_lab",
                        "label": "Examine Relic in Artifact Lab",
                        "style": "primary",
                    }
                )
            choices.append({"id": "dismiss", "label": "Continue Expedition", "style": "secondary"})
            event = {
                "id": _event_id(generator),
                "event_type": "salvage",
                "title": f"{poi_label or 'Ancient Ruin Cache'} Discovered",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "flavor_line": flavor_line,
                "mechanics_line": (
                    f"Recovered {display_label} (d100={salvage['roll']}, Condition: {cond_label}). "
                    "Added to inventory."
                ),
                "resolved": False,
                "salvage": salvage,
                "inventory_index": inv_idx,
                "relic_name": relic_name,
                "matched_item": matched_item,
                "choices": choices,
            }
    elif poi == "alliance_outpost" and not target_hex.get("cleared"):
        expedition["alliances_met"] = int(expedition.get("alliances_met", 0)) + 1
        event = _build_alliance_event(
            data,
            working_char,
            day=day,
            watch=watch,
            hex_coord=hex_coord,
            terrain=terrain,
            rng=generator,
        )
    else:
        camp_mods = get_active_campaign_modifiers(working_char)
        exp_sector_id = str(expedition.get("sector_id") or "").strip().lower()
        active_nemesis = expedition.get("active_sector_nemesis")
        spawned_nemesis = False
        if (
            isinstance(active_nemesis, dict)
            and active_nemesis.get("status") != "defeated"
            and not expedition.get("nemesis_clashed_this_run")
            and generator.random() < 0.35
        ):
            fresh_nem = get_nemesis_in_sector(working_char, exp_sector_id) or active_nemesis
            if fresh_nem.get("status") != "defeated":
                spawned_nemesis = True
                nem_creature = build_nemesis_combat_creature(fresh_nem, working_char)
                nem_hp = int(nem_creature["stats"]["hit_points"])
                travel_prose = narrate_hex_travel(
                    explorer_name,
                    terrain,
                    watch_label,
                    robot_name=robot_name,
                    rng=generator,
                )
                event = {
                    "id": _event_id(generator),
                    "event_type": "encounter",
                    "is_nemesis": True,
                    "nemesis_id": fresh_nem["nemesis_id"],
                    "nemesis_snapshot": copy.deepcopy(fresh_nem),
                    "title": f"Nemesis Ambush: {fresh_nem['display_name']}",
                    "terrain": terrain,
                    "terrain_label": terrain_lbl,
                    "hex_coord": hex_coord,
                    "day": day,
                    "watch": watch,
                    "watch_label": watch_label,
                    "flavor_line": (
                        f"{travel_prose} \"{fresh_nem['taunt_line']}\" "
                        f"{fresh_nem['display_name']} step out across the trail!"
                    ),
                    "mechanics_line": (
                        f"Named Wasteland Nemesis ({fresh_nem['grudge_label']}, "
                        f"Bounty {fresh_nem['bounty_domars']} Domars) · "
                        f"HP {nem_hp}, AC {nem_creature['combat_profile']['armor_class']}."
                    ),
                    "resolved": False,
                    "creature_slug": nem_creature["slug"],
                    "creature_name": nem_creature["name"],
                    "creature_image": nem_creature["image_url"],
                    "custom_creature": nem_creature,
                    "encounter_roll": {
                        "count": 1,
                        "total_hp": nem_hp,
                        "individuals": [{"index": 1, "hp": nem_hp, "rolls": []}],
                    },
                    "target_name": fresh_nem["display_name"],
                    "choices": [
                        {"id": "fight_arena", "label": "Fight Nemesis in Combat Arena", "style": "danger"},
                        {"id": "parley", "label": "Parley / Swap Intel (CH Roll)", "style": "secondary"},
                        {"id": "evade", "label": "Evade Ambush (DX Roll)", "style": "secondary"},
                    ],
                }
        if not spawned_nemesis:
            event_roll = generator.random()
        else:
            event_roll = 1.0
        if not spawned_nemesis and event_roll < 0.42:
            spawned_mutant_flora = False
            enc: dict[str, Any] | None = None
            if (
                bool(camp_mods.get("mutant_bloom"))
                and data.plant_mutations
                and (terrain in ("forest", "ruins") or exp_sector_id == "bramble-verge")
                and generator.random() < 0.30
            ):
                spawned_mutant_flora = True
                flora = build_mutant_flora_encounter(
                    data,
                    terrain=terrain,
                    difficulty=1 if exp_sector_id != "bramble-verge" else 2,
                    rng=generator,
                )
                budget = compute_party_power_budget(working_char)
                raw_hp = int(flora.get("hp_rolled") or flora["stats"].get("hit_points") or 16)
                balanced_hp = max(8, min(raw_hp, int(budget["max_single_hp"])))
                mut_summary = ", ".join(m["name"] for m in flora.get("plant_mutations") or [])
                travel_prose = narrate_hex_travel(
                    explorer_name,
                    terrain,
                    watch_label,
                    robot_name=robot_name,
                    rng=generator,
                )
                event = {
                    "id": _event_id(generator),
                    "event_type": "encounter",
                    "is_mutant_flora": True,
                    "title": f"Mutant Bloom: {flora['name']}",
                    "terrain": terrain,
                    "terrain_label": terrain_lbl,
                    "hex_coord": hex_coord,
                    "day": day,
                    "watch": watch,
                    "watch_label": watch_label,
                    "flavor_line": (
                        f"{travel_prose} Luminous tendrils uncoil across the trail — a wild "
                        f"{flora['name']} bursts from the undergrowth!"
                    ),
                    "mechanics_line": (
                        f"Mutant Bloom Encounter · 1978 Plant Mutations: {mut_summary} · "
                        f"HP {balanced_hp}, AC {flora['combat_profile']['armor_class']}."
                    ),
                    "resolved": False,
                    "creature_slug": flora["slug"],
                    "creature_name": flora["name"],
                    "creature_image": flora["image_url"],
                    "custom_creature": flora,
                    "plant_mutations": flora.get("plant_mutations") or [],
                    "encounter_roll": {
                        "count": 1,
                        "total_hp": balanced_hp,
                        "individuals": [{"index": 1, "hp": balanced_hp, "rolls": []}],
                    },
                    "gm_balance": {
                        "balanced": True,
                        "adjusted": balanced_hp != raw_hp,
                        "tier_label": budget["tier_label"],
                        "max_total_hp": budget["max_total_hp"],
                        "max_single_hp": budget["max_single_hp"],
                        "total_hp": balanced_hp,
                        "count": 1,
                    },
                    "target_name": flora["name"],
                    "choices": [
                        {"id": "fight_arena", "label": "Fight Flora in Combat Arena", "style": "danger"},
                        {"id": "parley", "label": "Harvest / Calm (CH Roll)", "style": "secondary"},
                        {"id": "evade", "label": "Evade Tendrils (DX Roll)", "style": "secondary"},
                    ],
                }
            elif (
                camp_mods.get("preset_id") == "mech-lands-rebellion"
                and exp_sector_id in ("mech-land-fringe-44", "rustbelt-deadlands")
                and isinstance(data.robots, dict)
                and (data.robots.get("archetypes") or [])
                and generator.random() < float(camp_mods.get("robot_encounter_weight_bonus") or 0.25)
            ):
                robot_pool = [
                    r for r in (data.robots.get("archetypes") or []) if isinstance(r, dict) and r.get("id")
                ]
                chosen_arch = generator.choice(robot_pool)
                enc = {
                    "encounter_type": "robot",
                    "roll": 20,
                    "name": f"Think-Tank Patrol: {chosen_arch.get('name', 'Robotic Unit')}",
                    "robot": {"archetype": chosen_arch},
                }
            if not spawned_mutant_flora:
                if enc is None:
                    enc = roll_terrain_encounter(data, terrain, rng=generator)
                enc_type = enc.get("encounter_type")
                if enc_type in ("creature", "android") and isinstance(enc.get("creature"), dict):
                    enc = balance_expedition_encounter(data, working_char, terrain, enc, generator)
                    creature = enc["creature"]
                    gm_balance = enc.get("gm_balance") or {}
                    reaction = roll_reaction(
                        data,
                        charisma=_clamp_attr(working_char.attributes.charisma),
                        pc_type=working_char.character_type.value,
                        npc_type="Mutated Animal",
                        rng=generator,
                    )
                    travel_prose = narrate_hex_travel(
                        explorer_name,
                        terrain,
                        watch_label,
                        robot_name=robot_name,
                        rng=generator,
                    )
                    count = int((enc.get("encounter_roll") or {}).get("count") or 1)
                    total_hp = int((enc.get("encounter_roll") or {}).get("total_hp") or 0)
                    flavor_line = (
                        f"{travel_prose} Suddenly, {count} {creature['name']} emerges across the path "
                        f"({reaction['reaction']})!"
                    )
                    gm_note = (
                        f" · GM Balanced for {gm_balance.get('tier_label', 'Solo')} ({total_hp} HP total)"
                        if gm_balance
                        else ""
                    )
                    event = {
                        "id": _event_id(generator),
                        "event_type": "encounter",
                        "title": f"Encounter: {creature['name']}",
                        "terrain": terrain,
                        "terrain_label": terrain_lbl,
                        "hex_coord": hex_coord,
                        "day": day,
                        "watch": watch,
                        "watch_label": watch_label,
                        "flavor_line": flavor_line,
                        "mechanics_line": (
                            f"Terrain Encounter (1d20={enc['roll']}): {count}x {creature['name']} · "
                            f"Reaction: {reaction['reaction']}{gm_note}."
                        ),
                        "resolved": False,
                        "creature_slug": creature["slug"],
                        "creature_name": creature["name"],
                        "creature_image": creature.get("image") or creature.get("image_url"),
                        "encounter_roll": enc.get("encounter_roll"),
                        "gm_balance": gm_balance,
                        "reaction": reaction,
                        "target_name": creature["name"],
                        "choices": [
                            {"id": "fight_arena", "label": "Fight in Combat Arena", "style": "danger"},
                            {"id": "parley", "label": "Parley (CH Roll)", "style": "secondary"},
                            {"id": "evade", "label": "Evade (DX Roll)", "style": "secondary"},
                        ],
                    }
                elif enc_type == "alliance" and isinstance(enc.get("alliance"), dict):
                    event = _build_alliance_event(
                        data,
                        working_char,
                        day=day,
                        watch=watch,
                        hex_coord=hex_coord,
                        terrain=terrain,
                        rng=generator,
                        alliance=enc["alliance"],
                    )
                elif enc_type == "robot" and isinstance(enc.get("robot"), dict):
                    archetype = enc["robot"].get("archetype") or {}
                    robot_stage = _infer_robot_archetype_stage(archetype)
                    op_mode = resolve_robot_operational_mode(
                        {"source_data": archetype, **enc["robot"]}, rng=generator
                    )
                    clearance = evaluate_robot_clearance(working_char, robot_stage)
                    robot_title = str(enc.get("name") or "Robotic Unit")
                    robot_slug = str(archetype.get("id") or "").strip()
                    combat_robot_meta: dict[str, Any] = {}
                    if robot_slug:
                        combat_robot = build_combat_creature_from_robot(archetype, slug=robot_slug)
                        budget = compute_party_power_budget(working_char)
                        raw_hp = int(archetype.get("hit_points") or 40)
                        balanced_hp = max(12, min(raw_hp, int(budget["max_single_hp"])))
                        combat_robot_meta = {
                            "creature_slug": robot_slug,
                            "creature_name": robot_title,
                            "creature_image": combat_robot.get("image_url"),
                            "encounter_roll": {
                                "count": 1,
                                "total_hp": balanced_hp,
                                "individuals": [{"index": 1, "hp": balanced_hp, "rolls": []}],
                            },
                            "gm_balance": {
                                "balanced": True,
                                "adjusted": balanced_hp < raw_hp,
                                "tier_label": budget["tier_label"],
                                "max_total_hp": budget["max_total_hp"],
                                "max_single_hp": budget["max_single_hp"],
                                "total_hp": balanced_hp,
                                "count": 1,
                            },
                        }
                    travel_prose = narrate_hex_travel(
                        explorer_name,
                        terrain,
                        watch_label,
                        robot_name=robot_name,
                        species=explorer_species,
                        signature_mutation=explorer_sig_mut,
                        weather_id=weather_id,
                        rng=generator,
                    )
                    flavor_line = (
                        f"{travel_prose} Ahead, {robot_title} pivots its sensor dome and challenges "
                        f"{explorer_name} under Stage {robot_stage} protocol ({op_mode.upper()} mode)!"
                    )
                    robot_choices: list[dict[str, str]] = [
                        {
                            "id": "hijack_robot",
                            "label": "⚡ Hijack / Override Robot",
                            "style": "primary",
                        }
                    ]
                    if clearance.get("can_stand_down") or clearance.get("status") == "authorized":
                        robot_choices.append(
                            {
                                "id": "stage_override",
                                "label": f"Issue Stage {clearance['explorer_stage_id']} Override",
                                "style": "primary",
                            }
                        )
                    elif clearance.get("is_psh"):
                        robot_choices.append(
                            {
                                "id": "stage_override",
                                "label": "Attempt PSH Stage Override",
                                "style": "primary",
                            }
                        )
                    if robot_slug:
                        robot_choices.append(
                            {
                                "id": "fight_arena",
                                "label": "Fight Robot in Combat Arena",
                                "style": "danger",
                            }
                        )
                    robot_choices.extend(
                        [
                            {"id": "parley", "label": "Parley (CH Roll)", "style": "secondary"},
                            {"id": "evade", "label": "Evade Sensors (DX Roll)", "style": "secondary"},
                        ]
                    )
                    event = {
                        "id": _event_id(generator),
                        "event_type": "robot",
                        "title": robot_title,
                        "terrain": terrain,
                        "terrain_label": terrain_lbl,
                        "hex_coord": hex_coord,
                        "day": day,
                        "watch": watch,
                        "watch_label": watch_label,
                        "flavor_line": flavor_line,
                        "mechanics_line": str(clearance["summary"]),
                        "resolved": False,
                        "robot": enc["robot"],
                        "operational_mode": op_mode,
                        "security_stage": robot_stage,
                        "clearance": clearance,
                        "target_name": robot_title,
                        **combat_robot_meta,
                        "choices": robot_choices,
                    }
                elif enc_type == "tribesmen":
                    reaction = roll_reaction(
                        data,
                        charisma=_clamp_attr(working_char.attributes.charisma),
                        pc_type=working_char.character_type.value,
                        npc_type="Humanoid",
                        rng=generator,
                    )
                    tribe_title = str(enc.get("name") or "Wasteland Tribesmen")
                    travel_prose = narrate_hex_travel(
                        explorer_name,
                        terrain,
                        watch_label,
                        robot_name=robot_name,
                        rng=generator,
                    )
                    event = {
                        "id": _event_id(generator),
                        "event_type": "encounter",
                        "title": tribe_title,
                        "terrain": terrain,
                        "terrain_label": terrain_lbl,
                        "hex_coord": hex_coord,
                        "day": day,
                        "watch": watch,
                        "watch_label": watch_label,
                        "flavor_line": f"{travel_prose} Scouts from {tribe_title} hail the trail ({reaction['reaction']}).",
                        "mechanics_line": f"Terrain Encounter (1d20={enc['roll']}): {tribe_title} · Reaction: {reaction['reaction']}.",
                        "resolved": False,
                        "reaction": reaction,
                        "target_name": tribe_title,
                        "choices": [
                            {"id": "parley", "label": "Parley (CH Roll)", "style": "primary"},
                            {"id": "trade_domars", "label": "Barter Salvage (+15-40 Domars)", "style": "secondary"},
                            {"id": "evade", "label": "Evade (DX Roll)", "style": "secondary"},
                        ],
                    }
                else:
                    flavor_line = narrate_hex_travel(
                        explorer_name,
                        terrain,
                        watch_label,
                        robot_name=robot_name,
                        rng=generator,
                    )
                    event = {
                        "id": _event_id(generator),
                        "event_type": "travel",
                        "title": f"{terrain_lbl} Recon",
                        "terrain": terrain,
                        "terrain_label": terrain_lbl,
                        "hex_coord": hex_coord,
                        "day": day,
                        "watch": watch,
                        "watch_label": watch_label,
                        "flavor_line": flavor_line,
                        "mechanics_line": f"Entered {terrain_lbl} {hex_coord} cleanly. No immediate threats.",
                        "resolved": True,
                        "choices": [],
                    }
        elif event_roll < 0.60:
            salvage = roll_salvage(rng=generator, data=data)
            matched_item = salvage.get("matched_item")
            pouch_domars = (
                None
                if matched_item
                else parse_salvage_domar_pouch(str(salvage.get("description") or ""), rng=meta_rng)
            )
            if pouch_domars is not None:
                working_char = working_char.model_copy(
                    update={"domars": working_char.domars + pouch_domars}
                )
                working_char = _bump_campaign_stat(working_char, "domars_earned", pouch_domars)
                flavor_line = narrate_scavenge(
                    explorer_name,
                    terrain,
                    "domars",
                    domars=pouch_domars,
                    robot_name=robot_name,
                    rng=generator,
                )
                event = {
                    "id": _event_id(generator),
                    "event_type": "salvage",
                    "title": f"Wasteland Salvage: +{pouch_domars} Domars",
                    "terrain": terrain,
                    "terrain_label": terrain_lbl,
                    "hex_coord": hex_coord,
                    "day": day,
                    "watch": watch,
                    "watch_label": watch_label,
                    "flavor_line": flavor_line,
                    "mechanics_line": (
                        f"Opened a weathered domar pouch (d100={salvage['roll']}) holding "
                        f"+{pouch_domars} Domars (Total: {working_char.domars})."
                    ),
                    "resolved": True,
                    "domars_found": pouch_domars,
                    "choices": [],
                }
            else:
                salvage = _maybe_upgrade_salvage_to_relic(data, salvage, chance=0.30, rng=meta_rng)
                matched_item = salvage.get("matched_item")
                updated_inv, inv_idx, relic_name = _store_salvage_in_inventory(
                    working_char.inventory,
                    salvage,
                    source_label="Trail salvage",
                )
                working_char = working_char.model_copy(update={"inventory": updated_inv})
                cond_label = str(salvage["condition"]["condition"])
                display_label = relic_name or str(salvage.get("description") or "Ancient salvage")
                flavor_line = narrate_scavenge(
                    explorer_name,
                    terrain,
                    "relic" if matched_item else "supplies",
                    item_label=display_label,
                    robot_name=robot_name,
                    rng=generator,
                )
                salvage_choices: list[dict[str, str]] = []
                if matched_item:
                    salvage_choices.append(
                        {
                            "id": "examine_lab",
                            "label": "Examine Relic in Artifact Lab",
                            "style": "primary",
                        }
                    )
                salvage_choices.append(
                    {"id": "dismiss", "label": "Continue Expedition", "style": "secondary"}
                )
                event = {
                    "id": _event_id(generator),
                    "event_type": "salvage",
                    "title": "Wasteland Salvage Find",
                    "terrain": terrain,
                    "terrain_label": terrain_lbl,
                    "hex_coord": hex_coord,
                    "day": day,
                    "watch": watch,
                    "watch_label": watch_label,
                    "flavor_line": flavor_line,
                    "mechanics_line": (
                        f"Found {display_label} (d100={salvage['roll']}, Condition: {cond_label}). "
                        "Stashed in inventory."
                    ),
                    "resolved": False,
                    "salvage": salvage,
                    "inventory_index": inv_idx,
                    "relic_name": relic_name,
                    "matched_item": matched_item,
                    "choices": salvage_choices,
                }
        elif event_roll < 0.72:
            poison_intensity = generator.randint(4, 10)
            poison_source = (
                "mutant spore cloud"
                if terrain in ("forest", "water_areas")
                else "wasteland venom"
            )
            poison_res, working_char = apply_poison_exposure(
                data,
                working_char,
                intensity=poison_intensity,
                source=poison_source,
                rng=generator,
            )
            flavor_outcome = (
                "death_window"
                if poison_res["outcome"] == "paralytic"
                else str(poison_res["outcome"])
            )
            flavor_line = narrate_poison_event(
                explorer_name,
                poison_intensity,
                flavor_outcome,
                damage=int(poison_res.get("damage_taken") or 0),
                source=poison_source,
                rng=generator,
            )
            poison_choices: list[dict[str, str]] = []
            added_hazard = poison_res.get("hazard_added")
            if isinstance(added_hazard, dict):
                if _has_antidote_item(working_char):
                    poison_choices.append(
                        {
                            "id": "use_antidote",
                            "label": f"Administer Antidote (Intensity {poison_intensity})",
                            "style": "primary",
                        }
                    )
                if _has_cur_in_item(working_char):
                    poison_choices.append(
                        {
                            "id": "use_cur_in",
                            "label": "Inject Cur-In Dose (Full Cure)",
                            "style": "primary",
                        }
                    )
            poison_choices.append(
                {"id": "dismiss", "label": "Continue Expedition", "style": "secondary"}
            )
            event = {
                "id": _event_id(generator),
                "event_type": "poison",
                "title": f"Toxic Hazard (Intensity {poison_intensity})",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "flavor_line": flavor_line,
                "mechanics_line": str(poison_res["summary"]),
                "resolved": False,
                "poison_result": poison_res,
                "hazard_id": added_hazard.get("id") if isinstance(added_hazard, dict) else None,
                "poison_intensity": poison_intensity,
                "choices": poison_choices,
            }
        else:
            if meta_rng.random() < 0.72:
                event = _build_vignette_event(
                    working_char,
                    day=day,
                    watch=watch,
                    hex_coord=hex_coord,
                    terrain=terrain,
                    target_hex=target_hex,
                    expedition=expedition,
                    meta_rng=meta_rng,
                )
            else:
                flavor_line = narrate_hex_travel(
                    explorer_name,
                    terrain,
                    watch_label,
                    poi_kind=poi if isinstance(poi, str) else None,
                    robot_name=robot_name,
                    species=explorer_species,
                    signature_mutation=explorer_sig_mut,
                    weather_id=weather_id,
                    rng=generator,
                )
                landmark_title = str(target_hex.get("landmark_name") or f"Crossing {terrain_lbl}")
                event = {
                    "id": _event_id(generator),
                    "event_type": "travel",
                    "title": landmark_title,
                    "terrain": terrain,
                    "terrain_label": terrain_lbl,
                    "hex_coord": hex_coord,
                    "day": day,
                    "watch": watch,
                    "watch_label": watch_label,
                    "flavor_line": flavor_line,
                    "mechanics_line": f"Advanced to {landmark_title} {hex_coord} ({terrain_lbl}). Watch is now {watch_label}.",
                    "resolved": True,
                    "choices": [],
                }

    if str(event.get("event_type") or "") == "alliance" and poi != "alliance_outpost":
        expedition["alliances_met"] = int(expedition.get("alliances_met", 0)) + 1

    active_clock_threats = expedition.get("active_clock_threats") or []
    if (
        "Voice Machine Awakening" in active_clock_threats
        and str(event.get("event_type") or "") in ("robot", "encounter")
    ):
        event["clock_threat_note"] = "Voice Machine Awakening relay alert active in this sector."
        event["mechanics_line"] = f"{event['mechanics_line']} · Robotic threat alert active."

    event = _attach_living_event_meta(
        event,
        target_hex=target_hex,
        character=working_char,
        expedition=expedition,
        meta_rng=meta_rng,
        include_signature_choice=(str(event.get("event_type") or "") != "rescue_beacon"),
    )
    sync_sector_contract_progress(expedition)
    working_char = refresh_explorer_titles(working_char)

    if manifested_mutations:
        mut_names = ", ".join(str(m.get("name", "")) for m in manifested_mutations)
        event["mechanics_line"] = f"{event['mechanics_line']} Manifested mutation(s): {mut_names}!"
    if vehicle_step is not None:
        event["vehicle_step"] = vehicle_step
        if vehicle_notes:
            event["mechanics_line"] = f"{event['mechanics_line']} · {' · '.join(vehicle_notes)}"
        if vehicle_step.get("broke_down") and isinstance(active_vehicle, dict):
            event["flavor_line"] = (
                f"{event['flavor_line']} Midway through the push, the {active_vehicle['name']}'s "
                "drive shudders and stalls — field Jury-Rig Repair is required before sprinting again!"
            )

    expedition["pending_event"] = copy.deepcopy(event)
    updated_journal = append_journal_entry(
        working_char,
        day=day,
        watch=watch,
        hex_coord=hex_coord,
        terrain=terrain,
        event_type=str(event["event_type"]),
        title=str(event["title"]),
        flavor=str(event["flavor_line"]),
        mechanics=str(event["mechanics_line"]),
    )
    if manifested_mutations:
        for mut in manifested_mutations:
            mut_flavor = narrate_mutation_manifest(
                explorer_name,
                str(mut.get("name") or "Unknown Mutation"),
                str(mut.get("category") or "physical"),
                is_defect=bool(mut.get("is_defect", False)),
                rng=generator,
            )
            updated_journal = append_journal_entry(
                working_char.model_copy(update={"campaign_journal": updated_journal}),
                day=day,
                watch=watch,
                hex_coord=hex_coord,
                terrain=terrain,
                event_type="mutation",
                title=f"Mutation Manifested: {mut.get('name', 'Mutation')}",
                flavor=mut_flavor,
                mechanics=f"New {mut.get('category', 'physical')} mutation permanently manifested.",
            )

    updated_character = refresh_explorer_titles(
        working_char.model_copy(
            deep=True,
            update={
                "expedition_state": expedition,
                "campaign_journal": updated_journal,
            },
        )
    )
    return (
        {
            "expedition": expedition,
            "event": event,
            "manifested_mutations": manifested_mutations,
            "field_abilities": get_available_field_abilities(updated_character, expedition),
        },
        updated_character,
    )


def scavenge_current_hex(
    data: GameData,
    character: CharacterSheet,
    *,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Scavenge the current hex for Ancient relics, Domars, supplies, or wasteland danger."""
    if not isinstance(character.expedition_state, dict):
        raise ValueError("Character does not have an active expedition. Start one first.")
    if is_explorer_in_stasis(character):
        raise ValueError(
            "Explorer is suspended in a Stasis Chamber. Exit stasis at the medical bay before scavenging."
        )
    if is_explorer_fallen(character):
        raise ValueError(
            "Explorer is fallen (0 HP or fatal affliction). "
            "Stabilize in the Medical Bay or End Expedition first."
        )

    generator = _resolve_rng(rng)
    expedition = ensure_expedition_living_fields(copy.deepcopy(character.expedition_state))
    if is_vault_delve_active(expedition):
        raise ValueError(
            "You are inside an Ancient Vault delve. Complete the room, extract safely, or resolve the active encounter first."
        )
    blocking = has_blocking_encounter(expedition)
    if blocking is not None:
        title = str(blocking.get("title") or "the active encounter")
        raise ValueError(
            f"Resolve {title} (Fight, Parley, or Evade) before scavenging this hex."
        )
    cur_q = int(expedition.get("current_q", 0))
    cur_r = int(expedition.get("current_r", 0))
    current_hex = _find_hex(expedition, cur_q, cur_r)
    if current_hex is None:
        raise ValueError(f"Current hex ({cur_q}, {cur_r}) not found in expedition state.")

    if current_hex.get("poi") == "settlement":
        raise ValueError(
            "Haven Outpost is a safe settlement — visit the Trading Post to buy or sell gear."
        )
    if current_hex.get("scavenged"):
        raise ValueError("This hex has already been scavenged clean.")

    working_char = character.model_copy(deep=True)
    explorer_name = working_char.name or "Explorer"
    scav_robot, robot_name, _has_sensor, _has_med_patch = _get_companion_info(working_char)
    scav_vehicle = get_active_vehicle(working_char, expedition=expedition)
    vehicle_cargo_bonus = (
        int(scav_vehicle.get("cargo_bonus") or 0)
        if isinstance(scav_vehicle, dict) and scav_vehicle.get("status") == "operational"
        else 0
    )
    vehicle_cargo_domars = 10 * vehicle_cargo_bonus if vehicle_cargo_bonus >= 1 else 0
    vehicle_cargo_name = str(scav_vehicle["name"]) if vehicle_cargo_domars > 0 and scav_vehicle else ""
    salvage_domar_bonus_pct = 0
    if scav_robot is not None:
        scav_bond = compute_companion_bond_info(scav_robot)
        if int(scav_bond["bond_rank"]) >= 4:
            salvage_domar_bonus_pct += 15
        if "salvage-winch" in set(scav_bond["installed_modules"]):
            salvage_domar_bonus_pct += 20

    day = int(expedition.get("day", 1))
    watch = int(expedition.get("watch", 1)) + 1
    manifested_mutations: list[dict[str, Any]] = []
    expired_poisons: list[dict[str, Any]] = []
    if watch > 6:
        watch = 1
        day += 1
        tick_res, working_char = tick_survival_day(data, working_char, days=1, rng=generator)
        manifested_mutations = list(tick_res.get("manifested_mutations") or [])
        expired_poisons = list(tick_res.get("expired_poisons") or [])

    watch_label = WATCH_LABELS[watch]
    expedition["day"] = day
    expedition["watch"] = watch
    expedition["watch_label"] = watch_label

    terrain = str(current_hex.get("terrain") or "ruins")
    terrain_lbl = _terrain_label(terrain)
    hex_coord = format_hex_coord(cur_q, cur_r)

    if is_explorer_fallen(working_char):
        fallen_event_type = "poison" if expired_poisons else "survival_fallen"
        flavor_line = (
            f"Before {explorer_name} can comb {terrain_lbl}, the fatal affliction strikes at watch "
            "rollover. Scavenging halts here until stabilized or evacuated to Haven Outpost."
        )
        mechanics_line = (
            f"Fatal affliction struck at watch rollover on Day {day} ({watch_label}); "
            f"{explorer_name} collapsed to {working_char.current_hp}/{working_char.max_hp} HP. "
            "Hex was not marked scavenged and no loot was gained. Stabilize or evacuate to Haven."
        )
        if manifested_mutations:
            mut_names = ", ".join(str(m.get("name", "")) for m in manifested_mutations)
            mechanics_line = f"{mechanics_line} Manifested mutation(s): {mut_names}!"
        fallen_event: dict[str, Any] = {
            "id": _event_id(generator),
            "event_type": fallen_event_type,
            "title": "Fallen in the Wasteland",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "scene_image": HOMECOMING_EVAC_SCENE_IMAGE,
            "landmark_name": current_hex.get("landmark_name") or terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": flavor_line,
            "mechanics_line": mechanics_line,
            "resolved": True,
            "expired_poisons": expired_poisons,
            "choices": [],
        }
        expedition["pending_event"] = copy.deepcopy(fallen_event)
        updated_journal = append_journal_entry(
            working_char,
            day=day,
            watch=watch,
            hex_coord=hex_coord,
            terrain=terrain,
            event_type=fallen_event_type,
            title=fallen_event["title"],
            flavor=flavor_line,
            mechanics=mechanics_line,
        )
        updated_character = refresh_explorer_titles(
            working_char.model_copy(
                deep=True,
                update={
                    "expedition_state": expedition,
                    "campaign_journal": updated_journal,
                },
            )
        )
        return (
            {
                "expedition": expedition,
                "event": fallen_event,
                "manifested_mutations": manifested_mutations,
            },
            updated_character,
        )

    current_hex["scavenged"] = True

    outcome_roll = generator.random()
    if outcome_roll < 0.28:
        outcome = "relic"
    elif outcome_roll < 0.52:
        outcome = "domars"
    elif outcome_roll < 0.72:
        outcome = "supplies"
    elif outcome_roll < 0.84:
        outcome = "ambush"
    elif outcome_roll < 0.93:
        outcome = "hazard"
    else:
        outcome = "nothing"

    event: dict[str, Any]
    if outcome == "relic":
        salvage = roll_salvage(rng=generator, data=data)
        matched_item = salvage.get("matched_item")
        meta_scav_rng = random.Random(
            hash((int(expedition.get("seed") or 1978), day, watch, cur_q, cur_r, "scav"))
        )
        pouch_domars = (
            None
            if matched_item
            else parse_salvage_domar_pouch(str(salvage.get("description") or ""), rng=meta_scav_rng)
        )
        if pouch_domars is not None:
            if salvage_domar_bonus_pct > 0:
                pouch_domars = round(pouch_domars * (1.0 + salvage_domar_bonus_pct / 100.0))
            if vehicle_cargo_domars > 0:
                pouch_domars += vehicle_cargo_domars
            working_char = working_char.model_copy(
                update={"domars": min(MAX_CURRENCY_VALUE, working_char.domars + pouch_domars)}
            )
            working_char = _bump_campaign_stat(working_char, "domars_earned", pouch_domars)
            flavor_line = narrate_scavenge(
                explorer_name,
                terrain,
                "domars",
                domars=pouch_domars,
                robot_name=robot_name,
                rng=generator,
            )
            bonus_note = f" (+{salvage_domar_bonus_pct}% companion salvage bonus)" if salvage_domar_bonus_pct > 0 else ""
            cargo_note = (
                f" (+{vehicle_cargo_domars} Domars hauled via {vehicle_cargo_name})"
                if vehicle_cargo_domars > 0
                else ""
            )
            event = {
                "id": _event_id(generator),
                "event_type": "salvage",
                "title": f"Scavenge: +{pouch_domars} Domars",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "flavor_line": flavor_line,
                "mechanics_line": (
                    f"Opened a salvaged domar pouch (d100={salvage['roll']}) holding "
                    f"+{pouch_domars} Domars{bonus_note}{cargo_note} (Total: {working_char.domars})."
                ),
                "resolved": True,
                "domars_found": pouch_domars,
                "choices": [],
            }
        else:
            salvage = _maybe_upgrade_salvage_to_relic(data, salvage, chance=0.30, rng=meta_scav_rng)
            matched_item = salvage.get("matched_item")
            updated_inv, inv_idx, relic_name = _store_salvage_in_inventory(
                working_char.inventory,
                salvage,
                source_label="Hex scavenge",
            )
            working_char = working_char.model_copy(update={"inventory": updated_inv})
            cond_label = str(salvage["condition"]["condition"])
            display_label = relic_name or str(salvage.get("description") or "Ancient relic")
            flavor_line = narrate_scavenge(
                explorer_name,
                terrain,
                "relic",
                item_label=display_label,
                robot_name=robot_name,
                rng=generator,
            )
            choices: list[dict[str, str]] = []
            if matched_item:
                choices.append(
                    {
                        "id": "examine_lab",
                        "label": "Examine Relic in Artifact Lab",
                        "style": "primary",
                    }
                )
            choices.append({"id": "dismiss", "label": "Continue Expedition", "style": "secondary"})
            event = {
                "id": _event_id(generator),
                "event_type": "salvage",
                "title": "Scavenge: Ancient Salvage",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "flavor_line": flavor_line,
                "mechanics_line": (
                    f"Recovered {display_label} (d100={salvage['roll']}, Condition: {cond_label})."
                ),
                "resolved": False,
                "salvage": salvage,
                "inventory_index": inv_idx,
                "relic_name": relic_name,
                "matched_item": matched_item,
                "choices": choices,
            }
    elif outcome == "domars":
        domars_found = generator.randint(10, 45)
        if salvage_domar_bonus_pct > 0:
            domars_found = round(domars_found * (1.0 + salvage_domar_bonus_pct / 100.0))
        if vehicle_cargo_domars > 0:
            domars_found += vehicle_cargo_domars
        working_char = working_char.model_copy(
            update={"domars": min(MAX_CURRENCY_VALUE, working_char.domars + domars_found)}
        )
        working_char = _bump_campaign_stat(working_char, "domars_earned", domars_found)
        flavor_line = narrate_scavenge(
            explorer_name,
            terrain,
            "domars",
            domars=domars_found,
            robot_name=robot_name,
            rng=generator,
        )
        bonus_note = f" (+{salvage_domar_bonus_pct}% companion salvage bonus)" if salvage_domar_bonus_pct > 0 else ""
        cargo_note = (
            f" (+{vehicle_cargo_domars} Domars hauled via {vehicle_cargo_name})"
            if vehicle_cargo_domars > 0
            else ""
        )
        event = {
            "id": _event_id(generator),
            "event_type": "salvage",
            "title": f"Scavenge: +{domars_found} Domars",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": flavor_line,
            "mechanics_line": f"Recovered {domars_found} domars{bonus_note}{cargo_note} (Total: {working_char.domars}).",
            "resolved": True,
            "domars_found": domars_found,
            "choices": [],
        }
    elif outcome == "supplies":
        scav_mods = get_active_campaign_modifiers(working_char)
        scav_sector_id = str(expedition.get("sector_id") or "").strip().lower()
        if (
            bool(scav_mods.get("energy_cell_salvage_bonus"))
            and scav_sector_id in ("mech-land-fringe-44", "rustbelt-deadlands")
            and generator.random() < 0.45
        ):
            if generator.random() < 0.15:
                supply_name, supply_notes = (
                    "Solar Energy Cell",
                    "Reusable solar cell salvaged from a Mech-Lands harvester chassis.",
                )
            else:
                supply_name, supply_notes = (
                    "Chemical Energy Cell",
                    "Single-use 1978 chemical power cell salvaged from Mech-Lands wreckage.",
                )
        else:
            supply_name, supply_notes = generator.choice(
                (
                    ("Field Antidote", "Wasteland field antidote kit salvaged during expedition."),
                    ("Trail Rations", "Preserved wasteland travel rations (1 day)."),
                )
            )
        updated_inv, inv_idx = _stack_inventory_item(
            working_char.inventory,
            supply_name,
            notes=supply_notes,
            quantity=1,
        )
        working_char = working_char.model_copy(update={"inventory": updated_inv})
        flavor_line = narrate_scavenge(
            explorer_name,
            terrain,
            "supplies",
            item_label=supply_name,
            robot_name=robot_name,
            rng=generator,
        )
        event = {
            "id": _event_id(generator),
            "event_type": "salvage",
            "title": f"Scavenge: {supply_name}",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": flavor_line,
            "mechanics_line": f"Added 1x {supply_name} to explorer inventory.",
            "resolved": True,
            "inventory_index": inv_idx,
            "choices": [],
        }
    elif outcome == "ambush":
        enc = _roll_fallback_creature_encounter(data, terrain, generator)
        enc = balance_expedition_encounter(data, working_char, terrain, enc, generator)
        creature = enc["creature"]
        gm_balance = enc.get("gm_balance") or {}
        count = int((enc.get("encounter_roll") or {}).get("count") or 1)
        total_hp = int((enc.get("encounter_roll") or {}).get("total_hp") or 0)
        flavor_line = narrate_scavenge(
            explorer_name,
            terrain,
            "ambush",
            robot_name=robot_name,
            rng=generator,
        )
        gm_note = (
            f" · GM Balanced for {gm_balance.get('tier_label', 'Solo')} ({total_hp} HP total)"
            if gm_balance
            else ""
        )
        event = {
            "id": _event_id(generator),
            "event_type": "encounter",
            "title": f"Scavenge Ambush: {creature['name']}",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": f"{flavor_line} {count}x {creature['name']} lunges from cover!",
            "mechanics_line": f"Ambush during salvage: {count}x {creature['name']}{gm_note}.",
            "resolved": False,
            "creature_slug": creature["slug"],
            "creature_name": creature["name"],
            "creature_image": creature.get("image") or creature.get("image_url"),
            "encounter_roll": enc.get("encounter_roll"),
            "gm_balance": gm_balance,
            "target_name": creature["name"],
            "choices": [
                {"id": "fight_arena", "label": "Fight in Combat Arena", "style": "danger"},
                {"id": "evade", "label": "Evade Ambush (DX Roll)", "style": "secondary"},
            ],
        }
    elif outcome == "hazard":
        base_flavor = narrate_scavenge(
            explorer_name,
            terrain,
            "hazard",
            robot_name=robot_name,
            rng=generator,
        )
        if terrain in ("radioactive_zones", "ruins"):
            raw_intensity = generator.randint(5, 10)
            intensity, det_note = _compute_wilderness_radiation_intensity(
                raw_intensity, working_char, expedition
            )
            rad_res, working_char = apply_radiation_exposure(
                data,
                working_char,
                intensity=intensity,
                source="Scavenge Fallout Leak",
                rng=generator,
            )
            event = {
                "id": _event_id(generator),
                "event_type": "radiation",
                "title": f"Scavenge Hazard: Radiation (Intensity {intensity})",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "flavor_line": base_flavor,
                "mechanics_line": f"{rad_res['summary']}{det_note}",
                "resolved": False,
                "radiation_result": rad_res,
                "choices": [{"id": "dismiss", "label": "Step Back from Leak", "style": "secondary"}],
            }
        else:
            intensity = generator.randint(4, 9)
            poison_res, working_char = apply_poison_exposure(
                data,
                working_char,
                intensity=intensity,
                source="Ruptured Chemical Canister",
                rng=generator,
            )
            added_hazard = poison_res.get("hazard_added")
            hazard_choices: list[dict[str, str]] = []
            if isinstance(added_hazard, dict):
                if _has_antidote_item(working_char):
                    hazard_choices.append(
                        {
                            "id": "use_antidote",
                            "label": f"Administer Antidote (Intensity {intensity})",
                            "style": "primary",
                        }
                    )
                if _has_cur_in_item(working_char):
                    hazard_choices.append(
                        {
                            "id": "use_cur_in",
                            "label": "Inject Cur-In Dose (Full Cure)",
                            "style": "primary",
                        }
                    )
            hazard_choices.append(
                {"id": "dismiss", "label": "Continue Expedition", "style": "secondary"}
            )
            event = {
                "id": _event_id(generator),
                "event_type": "poison",
                "title": f"Scavenge Hazard: Toxic Leak (Intensity {intensity})",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "flavor_line": base_flavor,
                "mechanics_line": str(poison_res["summary"]),
                "resolved": False,
                "poison_result": poison_res,
                "hazard_id": added_hazard.get("id") if isinstance(added_hazard, dict) else None,
                "poison_intensity": intensity,
                "choices": hazard_choices,
            }
    else:
        flavor_line = narrate_scavenge(
            explorer_name,
            terrain,
            "nothing",
            robot_name=robot_name,
            rng=generator,
        )
        event = {
            "id": _event_id(generator),
            "event_type": "salvage",
            "title": "Scavenge: Picked Clean",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": flavor_line,
            "mechanics_line": f"Searched {hex_coord} ({terrain_lbl}) — nothing usable recovered.",
            "resolved": True,
            "choices": [],
        }

    scav_meta_rng = random.Random(
        hash((int(expedition.get("seed") or 1978), day, watch, cur_q, cur_r, "scav-meta"))
    )
    event = _attach_living_event_meta(
        event,
        target_hex=current_hex,
        character=working_char,
        expedition=expedition,
        meta_rng=scav_meta_rng,
    )
    sync_sector_contract_progress(expedition)
    working_char = refresh_explorer_titles(working_char)

    expedition["pending_event"] = copy.deepcopy(event)
    updated_journal = append_journal_entry(
        working_char,
        day=day,
        watch=watch,
        hex_coord=hex_coord,
        terrain=terrain,
        event_type=str(event["event_type"]),
        title=str(event["title"]),
        flavor=str(event["flavor_line"]),
        mechanics=str(event["mechanics_line"]),
    )
    updated_character = refresh_explorer_titles(
        working_char.model_copy(
            deep=True,
            update={
                "expedition_state": expedition,
                "campaign_journal": updated_journal,
            },
        )
    )
    return (
        {
            "expedition": expedition,
            "event": event,
            "manifested_mutations": manifested_mutations,
            "field_abilities": get_available_field_abilities(updated_character, expedition),
        },
        updated_character,
    )


def camp_and_rest(
    data: GameData,
    character: CharacterSheet,
    *,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Make camp until Dawn of the next day, advancing survival timers and recovering HP."""
    if not isinstance(character.expedition_state, dict):
        raise ValueError("Character does not have an active expedition. Start one first.")
    if is_explorer_in_stasis(character):
        raise ValueError(
            "Explorer is suspended in a Stasis Chamber. Exit stasis at the medical bay before making camp."
        )
    if is_explorer_fallen(character):
        raise ValueError(
            "Explorer is fallen (0 HP or fatal affliction). "
            "Stabilize in the Medical Bay or End Expedition first."
        )

    generator = _resolve_rng(rng)
    expedition = ensure_expedition_living_fields(copy.deepcopy(character.expedition_state))
    if is_vault_delve_active(expedition):
        raise ValueError(
            "You are inside an Ancient Vault delve. Complete the room, extract safely, or resolve the active encounter first."
        )
    blocking = has_blocking_encounter(expedition)
    if blocking is not None:
        title = str(blocking.get("title") or "the active encounter")
        raise ValueError(
            f"Resolve {title} (Fight, Parley, or Evade) before making camp."
        )
    cur_q = int(expedition.get("current_q", 0))
    cur_r = int(expedition.get("current_r", 0))
    current_hex = _find_hex(expedition, cur_q, cur_r)
    if current_hex is None:
        raise ValueError(f"Current hex ({cur_q}, {cur_r}) not found in expedition state.")

    working_char = character.model_copy(deep=True)
    explorer_name = working_char.name or "Explorer"
    robot, robot_name, _has_sensor, has_med_patch = _get_companion_info(working_char)

    day = int(expedition.get("day", 1)) + 1
    watch = 1
    watch_label = WATCH_LABELS[watch]
    expedition["day"] = day
    expedition["watch"] = watch
    expedition["watch_label"] = watch_label

    tick_res, working_char = tick_survival_day(data, working_char, days=1, rng=generator)
    manifested_mutations = list(tick_res.get("manifested_mutations") or [])
    expired_poisons = list(tick_res.get("expired_poisons") or [])

    terrain = str(current_hex.get("terrain") or "clear")
    terrain_lbl = _terrain_label(terrain)
    hex_coord = format_hex_coord(cur_q, cur_r)
    safe_haven = current_hex.get("poi") == "settlement"

    if is_explorer_fallen(working_char):
        healed_hp = 0
        ambushed = False
        ration_consumed = False
        ration_status = "haven_hearth" if safe_haven else "lean"
        rations_remaining = count_trail_rations(working_char)
        new_hp = working_char.current_hp
        flavor_line = (
            f"Before dawn breaks over {terrain_lbl}, the untreated toxin coursing through "
            f"{explorer_name}'s veins takes fatal hold. Camp rest cannot overcome the poison."
        )
        mechanics_line = (
            f"Untreated lethal poison expired overnight on Day {day} ({watch_label}); "
            f"{explorer_name} collapsed to {new_hp}/{working_char.max_hp} HP (0 HP camp healing applied)."
        )
        event: dict[str, Any] = {
            "id": _event_id(generator),
            "event_type": "poison",
            "title": "Fatal Toxin Expired Overnight",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": flavor_line,
            "mechanics_line": mechanics_line,
            "resolved": True,
            "expired_poisons": expired_poisons,
            "ration_status": ration_status,
            "ration_consumed": ration_consumed,
            "rations_remaining": rations_remaining,
            "choices": [],
        }
    else:
        weather_mods = get_weather_modifiers(expedition.get("weather"))
        weather_label = str((expedition.get("weather") or {}).get("label") or "")
        heal_dice = 2 if (safe_haven or has_med_patch) else 1
        heal_roll = roll_dice(heal_dice, 6, rng=generator)
        camp_weather_mod = 0 if safe_haven else int(weather_mods.get("camp_heal_mod", 0))
        camp_vehicle = get_active_vehicle(working_char, expedition=expedition)
        weather_sealed_by_vehicle = False
        if (
            not safe_haven
            and camp_weather_mod < 0
            and isinstance(camp_vehicle, dict)
            and camp_vehicle.get("status") == "operational"
            and bool(camp_vehicle.get("weather_sealed"))
        ):
            camp_weather_mod = 0
            weather_sealed_by_vehicle = True
        camp_mods = get_active_campaign_modifiers(working_char)
        harsh_wastes_active = bool(camp_mods.get("harsh_wastes", False))
        if safe_haven:
            ration_consumed = False
            ration_status = "haven_hearth"
            effective_heal_roll = max(1, heal_roll)
        else:
            ration_consumed, working_char = consume_trail_ration(working_char)
            if ration_consumed:
                ration_status = "fed"
                effective_heal_roll = max(1, heal_roll + camp_weather_mod + 2)
            else:
                ration_status = "lean"
                effective_heal_roll = max(1, (heal_roll + camp_weather_mod) // 2)
            if harsh_wastes_active:
                effective_heal_roll = max(1, effective_heal_roll - 2)
        plant_sun_bonus = 0
        camp_weather_id = str((expedition.get("weather") or {}).get("id") or "clear_sky").lower()
        if (
            not safe_haven
            and working_char.character_type == CharacterType.SENTIENT_PLANT
            and camp_weather_id not in ("fallout_storm", "ion_static")
        ):
            plant_sun_bonus = 2
            effective_heal_roll += plant_sun_bonus
        rations_remaining = count_trail_rations(working_char)
        old_hp = working_char.current_hp
        new_hp = (
            min(working_char.max_hp, old_hp + effective_heal_roll)
            if old_hp < working_char.max_hp
            else old_hp
        )
        healed_hp = max(0, new_hp - old_hp)
        working_char = working_char.model_copy(update={"current_hp": new_hp})

        base_ambush = 0.0 if safe_haven else (0.10 if robot is not None else 0.25)
        ambush_delta = 0.0 if safe_haven else float(weather_mods.get("ambush_delta", 0.0))
        ambush_chance = 0.0 if safe_haven else max(0.0, min(0.85, base_ambush + ambush_delta))
        ambushed = generator.random() < ambush_chance

        flavor_line = narrate_camp_rest(
            explorer_name,
            terrain,
            healed_hp,
            robot_name=robot_name,
            safe_haven=safe_haven,
            ambushed=ambushed,
            rng=generator,
        )
        ration_note = (
            " · Haven hearth meal (no ration used)"
            if ration_status == "haven_hearth"
            else (
                f" · Consumed 1 Trail Ration (+2 HP well-fed bonus; {rations_remaining} left)"
                if ration_status == "fed"
                else " · Lean camp (no Trail Rations; half recovery)"
            )
        )

        if ambushed:
            enc = _roll_fallback_creature_encounter(data, terrain, generator)
            enc = balance_expedition_encounter(data, working_char, terrain, enc, generator)
            creature = enc["creature"]
            gm_balance = enc.get("gm_balance") or {}
            count = int((enc.get("encounter_roll") or {}).get("count") or 1)
            total_hp = int((enc.get("encounter_roll") or {}).get("total_hp") or 0)
            gm_note = (
                f" · GM Balanced for {gm_balance.get('tier_label', 'Solo')} ({total_hp} HP total)"
                if gm_balance
                else ""
            )
            mechanics_line = (
                f"Night ambush on Day {day} ({watch_label})! {count}x {creature['name']} attacks camp "
                f"(Recovered {healed_hp} HP before alarm; now {new_hp}/{working_char.max_hp} HP)"
                f"{ration_note}{gm_note}."
            )
            event = {
                "id": _event_id(generator),
                "event_type": "ambush",
                "title": f"Night Ambush: {creature['name']}",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "flavor_line": f"{flavor_line} {count}x {creature['name']} bursts into camp!",
                "mechanics_line": mechanics_line,
                "resolved": False,
                "creature_slug": creature["slug"],
                "creature_name": creature["name"],
                "creature_image": creature.get("image") or creature.get("image_url"),
                "encounter_roll": enc.get("encounter_roll"),
                "gm_balance": gm_balance,
                "target_name": creature["name"],
                "ration_status": ration_status,
                "ration_consumed": ration_consumed,
                "rations_remaining": rations_remaining,
                "choices": [
                    {"id": "fight_arena", "label": "Fight in Combat Arena", "style": "danger"},
                    {"id": "evade", "label": "Evade into Darkness (DX Roll)", "style": "secondary"},
                ],
            }
        else:
            heal_source = (
                "Safe Haven (2d6)"
                if safe_haven
                else (
                    f"{robot_name} Medical Patch (2d6)"
                    if has_med_patch and robot_name
                    else "Wild Camp (1d6)"
                )
            )
            weather_camp_note = (
                f" · Sheltered inside sealed {camp_vehicle['name']} ({weather_label} penalty negated)"
                if weather_sealed_by_vehicle and isinstance(camp_vehicle, dict)
                else (
                    f" · {weather_label} ({camp_weather_mod:+d} HP exposure)"
                    if camp_weather_mod != 0 and weather_label
                    else ""
                )
            )
            harsh_camp_note = (
                " · Harsh Wastes (-2 wild camp recovery)"
                if (not safe_haven and harsh_wastes_active)
                else ""
            )
            plant_camp_note = (
                " · Sentient Plant sunlit recovery (+2 HP)"
                if plant_sun_bonus > 0
                else ""
            )
            mechanics_line = (
                f"Rested until Day {day} Dawn ({heal_source}: rolled {heal_roll}{weather_camp_note}"
                f"{harsh_camp_note}{plant_camp_note}{ration_note}, restored {healed_hp} HP -> {new_hp}/{working_char.max_hp} HP)."
            )
            camp_campaign = get_active_campaign(working_char) if safe_haven else None
            camp_haven_tier = int(
                ((camp_campaign or {}).get("haven_prosperity") or {}).get("tier", 0)
            )
            camp_scene_image = (
                resolve_haven_scene_image(camp_haven_tier)
                if safe_haven
                else CAMPFIRE_SCENE_IMAGE
            )
            event = {
                "id": _event_id(generator),
                "event_type": "camp",
                "title": "Safe Haven Rest" if safe_haven else f"Camp Rest ({terrain_lbl})",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "scene_image": camp_scene_image,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "flavor_line": flavor_line,
                "mechanics_line": mechanics_line,
                "resolved": True,
                "ration_status": ration_status,
                "ration_consumed": ration_consumed,
                "rations_remaining": rations_remaining,
                "weather_sealed_by_vehicle": weather_sealed_by_vehicle,
                "choices": [],
            }

    camp_meta_rng = random.Random(
        hash((int(expedition.get("seed") or 1978), day, watch, cur_q, cur_r, "camp-meta"))
    )
    expedition = ensure_expedition_living_fields(expedition)
    expedition["weather"] = roll_sector_weather(terrain, watch, rng=camp_meta_rng)
    event = _attach_living_event_meta(
        event,
        target_hex=current_hex,
        character=working_char,
        expedition=expedition,
        meta_rng=camp_meta_rng,
    )
    if not ambushed and not is_explorer_fallen(working_char):
        reflection = generate_campfire_reflection(
            working_char,
            str(expedition.get("sector_name") or "the Gamma Sector"),
            terrain,
            rng=camp_meta_rng,
        )
        event["campfire_reflection"] = reflection["reflection"]

    if manifested_mutations:
        mut_names = ", ".join(str(m.get("name", "")) for m in manifested_mutations)
        event["mechanics_line"] = f"{event['mechanics_line']} Manifested: {mut_names}!"

    expedition["pending_event"] = copy.deepcopy(event)
    updated_journal = append_journal_entry(
        working_char,
        day=day,
        watch=watch,
        hex_coord=hex_coord,
        terrain=terrain,
        event_type=str(event["event_type"]),
        title=str(event["title"]),
        flavor=str(event["flavor_line"]),
        mechanics=str(event["mechanics_line"]),
    )
    if manifested_mutations:
        for mut in manifested_mutations:
            mut_flavor = narrate_mutation_manifest(
                explorer_name,
                str(mut.get("name") or "Unknown Mutation"),
                str(mut.get("category") or "physical"),
                is_defect=bool(mut.get("is_defect", False)),
                rng=generator,
            )
            updated_journal = append_journal_entry(
                working_char.model_copy(update={"campaign_journal": updated_journal}),
                day=day,
                watch=watch,
                hex_coord=hex_coord,
                terrain=terrain,
                event_type="mutation",
                title=f"Mutation Manifested: {mut.get('name', 'Mutation')}",
                flavor=mut_flavor,
                mechanics=f"New {mut.get('category', 'physical')} mutation permanently manifested.",
            )

    updated_character = refresh_explorer_titles(
        working_char.model_copy(
            deep=True,
            update={
                "expedition_state": expedition,
                "campaign_journal": updated_journal,
            },
        )
    )
    return (
        {
            "expedition": expedition,
            "event": event,
            "healed_hp": healed_hp,
            "ration_status": ration_status,
            "ration_consumed": ration_consumed,
            "rations_remaining": rations_remaining,
            "manifested_mutations": manifested_mutations,
            "ambushed": ambushed,
            "field_abilities": get_available_field_abilities(updated_character, expedition),
        },
        updated_character,
    )


def resolve_expedition_choice(
    data: GameData,
    character: CharacterSheet,
    choice_id: str,
    *,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Resolve an interactive expedition event choice cleanly without ever soft-locking."""
    if not isinstance(character.expedition_state, dict):
        raise ValueError("Character does not have an active expedition. Start one first.")

    cleaned_choice = (choice_id or "").strip().lower()
    if cleaned_choice not in _VALID_CHOICE_IDS:
        raise ValueError(
            f"Unsupported choice_id {choice_id!r}. "
            f"Valid choices: {', '.join(sorted(_VALID_CHOICE_IDS))}."
        )
    if is_explorer_in_stasis(character) and cleaned_choice != "dismiss":
        raise ValueError(
            "Explorer is suspended in a Stasis Chamber. Exit stasis at the medical bay before taking field actions."
        )
    if is_explorer_fallen(character) and cleaned_choice not in ("use_antidote", "use_cur_in", "dismiss"):
        raise ValueError(
            "Explorer is fallen (0 HP or fatal affliction). Stabilize or evacuate to Haven before taking field actions."
        )

    generator = _resolve_rng(rng)
    expedition = copy.deepcopy(character.expedition_state)
    cur_q = int(expedition.get("current_q", 0))
    cur_r = int(expedition.get("current_r", 0))
    current_hex = _find_hex(expedition, cur_q, cur_r)
    if current_hex is None:
        raise ValueError(f"Current hex ({cur_q}, {cur_r}) not found in expedition state.")

    working_char = character.model_copy(deep=True)
    explorer_name = working_char.name or "Explorer"
    _robot, robot_name, _has_sensor, _has_med_patch = _get_companion_info(working_char)

    day = int(expedition.get("day", 1))
    watch = int(expedition.get("watch", 1))
    watch_label = WATCH_LABELS.get(watch, "Morning")
    terrain = str(current_hex.get("terrain") or "clear")
    terrain_lbl = _terrain_label(terrain)
    hex_coord = format_hex_coord(cur_q, cur_r)
    sector_name = str(expedition.get("sector_name") or "the Gamma Sector")
    pending = copy.deepcopy(expedition.get("pending_event") or {})
    if cleaned_choice != "dismiss" and bool(pending.get("resolved")):
        raise ValueError("This expedition event has already been resolved.")
    if cleaned_choice != "dismiss" and "choices" in pending:
        raw_choices = pending.get("choices")
        if isinstance(raw_choices, list):
            if len(raw_choices) == 0:
                raise ValueError("This expedition event has already been resolved.")
            allowed_choice_ids = {
                str(c.get("id") or "").strip().lower()
                for c in raw_choices
                if isinstance(c, dict) and c.get("id")
            }
            if cleaned_choice not in allowed_choice_ids:
                raise ValueError(
                    f"Choice '{cleaned_choice}' is not available for this expedition event."
                )

    target_name = str(
        pending.get("target_name")
        or pending.get("creature_name")
        or (pending.get("alliance") or {}).get("name")
        or "the wasteland encounter"
    )
    weather_mods = get_weather_modifiers(expedition.get("weather"))
    weather_label = str((expedition.get("weather") or {}).get("label") or "")

    xp_awarded = 0
    domars_delta = 0
    signal_fragment_recovered: dict[str, Any] | None = None
    rescue_completed_beacon_id: str | None = None
    outcome = cleaned_choice
    resolved_event: dict[str, Any]

    if cleaned_choice == "rescue_triage":
        rm = expedition.get("rescue_mission")
        if not isinstance(rm, dict) or not bool(pending.get("is_rescue_encounter")):
            raise ValueError("No active SOS rescue beacon encounter to triage.")
        fallen_name = str(rm.get("fallen_char_name") or pending.get("fallen_char_name") or "Survivor")
        has_medikit = any(
            entry.quantity > 0 and "medi-kit" in entry.name.strip().lower()
            for entry in working_char.inventory
        )
        comp = get_active_companion_robot(working_char)
        has_med_robot = bool(
            comp is not None and str(comp.get("tier") or "").strip().lower() == "medical_recon"
        )
        if has_medikit or has_med_robot:
            succeeded = True
            check_note = (
                "Auto-Pass (Medi-Kit triage)"
                if has_medikit
                else f"Auto-Pass ({robot_name or 'Medical/Recon Companion Bot'})"
            )
        else:
            dx_mod = int(working_char.modifiers.dx_to_hit_mod)
            in_mod = int(working_char.modifiers.in_artifact_mod)
            best_mod = max(dx_mod, in_mod)
            raw_roll = roll_dice(2, 6, rng=generator)
            total = raw_roll + best_mod
            succeeded = total >= 8
            check_note = (
                f"Field Extraction 2d6={raw_roll} ({best_mod:+d}) = {total} "
                f"{'>=' if succeeded else '<'} 8"
            )

        if succeeded:
            rm["completed"] = True
            current_hex["cleared"] = True
            rescue_completed_beacon_id = str(rm["beacon_id"])
            outcome = "rescue_triage_success"
            resolved_event = {
                "id": _event_id(generator),
                "event_type": "rescue_beacon",
                "title": f"Survivor Extracted: {fallen_name}",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "scene_image": HOMECOMING_VICTORY_SCENE_IMAGE,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "is_rescue_encounter": True,
                "beacon_id": rescue_completed_beacon_id,
                "fallen_char_id": str(rm["fallen_char_id"]),
                "fallen_char_name": fallen_name,
                "flavor_line": (
                    f"{explorer_name} pops smoke, stabilizes {fallen_name}'s vitals, and locks "
                    "the emergency extraction harness before the wasteland threat can close in!"
                ),
                "mechanics_line": (
                    f"{check_note} -> EXTRACTION SUCCESS! {fallen_name} evacuated safely to Broken Spindle."
                ),
                "resolved": True,
                "choices": [],
            }
        else:
            chip = roll_dice(1, 6, rng=generator)
            new_hp = max(0, int(working_char.current_hp) - chip)
            working_char = working_char.model_copy(update={"current_hp": new_hp})
            outcome = "rescue_triage_failed"
            resolved_event = {
                **pending,
                "id": _event_id(generator),
                "title": f"Extraction Interrupted: {fallen_name}",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "flavor_line": (
                    f"{target_name} lunges through the dust as {explorer_name} scrambles to strap "
                    f"{fallen_name} in, clipping armor plates before falling back to cover."
                ),
                "mechanics_line": (
                    f"{check_note} -> FAILED! Took {chip} HP skirmish damage "
                    f"(HP {new_hp}/{working_char.max_hp}). Fight the threat or retry extraction!"
                ),
                "resolved": False,
                "choices": list(pending.get("choices") or []),
            }
    elif cleaned_choice == "enter_vault_delve":
        delve_res, updated_delve_char = start_vault_delve(data, working_char, rng=generator)
        return (
            {
                **delve_res,
                "outcome": "vault_delve_started",
                "xp_awarded": 0,
                "domars_delta": 0,
                "experience_status": get_experience_status(updated_delve_char),
            },
            updated_delve_char,
        )

    elif cleaned_choice == "breach_vault":
        if current_hex.get("cleared") or expedition.get("objective_completed"):
            raise ValueError("This Ancient Vault has already been breached.")
        vault_xp_mult = float(get_active_campaign_modifiers(working_char)["vault_xp_mult"])
        xp_res, working_char = award_experience(
            working_char,
            round(500 * vault_xp_mult),
            reason=f"Breached Ancient Vault in {sector_name}",
        )
        xp_awarded = int(xp_res["xp_awarded"])

        salvage = roll_salvage(rng=generator, data=data)
        if not salvage.get("matched_item"):
            random_art = roll_random_artifact(data, rng=generator)
            salvage = {
                "roll": None,
                "description": str(random_art["item"]["name"]),
                "matched_item": random_art["item"],
                "condition": random_art["condition"],
                "mystery_image_url": random_art["mystery_image_url"],
            }

        updated_inv, inv_idx, relic_name = _store_salvage_in_inventory(
            working_char.inventory,
            salvage,
            source_label="Ancient Vault Relic",
        )
        new_lore = list(working_char.discovered_lore or [])
        if "slate-vault-echoes" not in new_lore:
            new_lore.append("slate-vault-echoes")
        working_char = working_char.model_copy(
            update={"inventory": updated_inv, "discovered_lore": new_lore}
        )
        working_char = _bump_campaign_stat(working_char, "vaults_breached", 1)
        current_hex["cleared"] = True
        current_hex["scavenged"] = True
        expedition["objective_completed"] = True
        sync_sector_contract_progress(expedition)

        if has_active_campaign(working_char):
            bv_sector_id = str(expedition.get("sector_id") or get_sector_profile(sector_name)["id"])
            bv_camp = get_active_campaign(working_char)
            if bv_camp is not None and bool(bv_camp.get("is_endless")):
                _, working_char = record_endless_vault_clear(
                    working_char,
                    str(expedition.get("expedition_id") or bv_sector_id),
                    bv_sector_id,
                )
            else:
                signal_fragment_recovered, working_char = recover_signal_fragment(
                    working_char,
                    bv_sector_id,
                    sector_name,
                )
            _, working_char = sync_campaign_spine_progress(working_char)

        flavor_line = narrate_vault_objective(
            explorer_name,
            sector_name,
            robot_name=robot_name,
            rng=generator,
        )
        cond_label = str(salvage["condition"]["condition"])
        frag_suffix = (
            f" Recovered Signal Fragment {signal_fragment_recovered['code']}."
            if signal_fragment_recovered is not None
            else ""
        )
        mechanics_line = (
            f"Ancient Vault breached! Awarded +{xp_awarded} XP and recovered {relic_name} "
            f"(Condition: {cond_label}).{frag_suffix}"
        )
        outcome = "vault_breached"
        resolved_event = {
            "id": _event_id(generator),
            "event_type": "vault_objective",
            "title": "Ancient Vault Breached!",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": flavor_line,
            "mechanics_line": mechanics_line,
            "resolved": True,
            "salvage": salvage,
            "inventory_index": inv_idx,
            "relic_name": relic_name,
            "matched_item": salvage.get("matched_item"),
            "choices": [
                {
                    "id": "examine_lab",
                    "label": "Examine Vault Relic in Artifact Lab",
                    "style": "primary",
                },
                {
                    "id": "dismiss",
                    "label": "Continue Exploring Sector",
                    "style": "secondary",
                },
            ],
        }
    elif cleaned_choice == "use_rejuv_bay":
        if current_hex.get("cleared") and bool(pending.get("resolved")):
            raise ValueError("This Ancient Medical Bunker has already been resolved.")
        med_res, working_char = apply_advanced_medical_device(
            data,
            working_char,
            "rejuv_chamber",
            rng=generator,
        )
        current_hex["cleared"] = True
        flavor_line = narrate_advanced_medical(
            explorer_name,
            "rejuv_chamber",
            healed_hp=int(med_res.get("hp_restored") or 0),
            cured_count=len(med_res.get("hazards_cleared") or []),
            rng=generator,
        )
        outcome = "rejuv_complete"
        resolved_event = {
            "id": _event_id(generator),
            "event_type": "medical_bunker",
            "title": "Rejuv-Chamber Cycle Complete",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": flavor_line,
            "mechanics_line": str(med_res["summary"]),
            "resolved": True,
            "choices": [],
        }
    elif cleaned_choice == "scavenge_bunker":
        if current_hex.get("cleared") and bool(pending.get("resolved")):
            raise ValueError("This Ancient Medical Bunker has already been resolved.")
        supply_name, supply_notes = generator.choice(
            (
                ("Cur-In Dose", "Pre-Cataclysm universal poison cure scavenged from medical bunker."),
                ("Anti-Radiation Serum", "Pre-Cataclysm radiation chelator scavenged from medical bunker."),
            )
        )
        domars_delta = generator.randint(10, 25)
        updated_inv, inv_idx = _stack_inventory_item(
            working_char.inventory,
            supply_name,
            notes=supply_notes,
            quantity=1,
        )
        working_char = working_char.model_copy(
            update={
                "inventory": updated_inv,
                "domars": working_char.domars + domars_delta,
            }
        )
        working_char = _bump_campaign_stat(working_char, "domars_earned", domars_delta)
        current_hex["cleared"] = True
        current_hex["scavenged"] = True
        flavor_line = narrate_scavenge(
            explorer_name,
            terrain,
            "supplies",
            item_label=supply_name,
            robot_name=robot_name,
            rng=generator,
        )
        outcome = "bunker_scavenged"
        resolved_event = {
            "id": _event_id(generator),
            "event_type": "medical_bunker",
            "title": f"Medical Bunker Salvage: {supply_name}",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": flavor_line,
            "mechanics_line": f"Recovered 1x {supply_name} and {domars_delta} domars of clinic gear.",
            "resolved": True,
            "inventory_index": inv_idx,
            "choices": [],
        }
    elif cleaned_choice == "accept_aid":
        if current_hex.get("cleared") and bool(pending.get("resolved")):
            raise ValueError("This alliance encounter has already been resolved.")
        heal_roll = roll_dice(2, 6, rng=generator)
        old_hp = working_char.current_hp
        new_hp = min(working_char.max_hp, old_hp + heal_roll) if old_hp < working_char.max_hp else old_hp
        healed_hp = max(0, new_hp - old_hp)
        alliance_info = pending.get("alliance") if isinstance(pending.get("alliance"), dict) else {}
        alliance_name = str(alliance_info.get("name") or target_name)
        is_healers = "healer" in alliance_name.lower()

        hazards = copy.deepcopy(working_char.active_hazards)
        cleared_poison = 0
        if is_healers:
            kept: list[dict[str, Any]] = []
            for h in hazards:
                if h.get("kind") in POISON_HAZARD_KINDS:
                    cleared_poison += 1
                else:
                    kept.append(h)
            hazards = kept

        working_char = working_char.model_copy(
            update={"current_hp": new_hp, "active_hazards": hazards}
        )
        alliance_id = str(alliance_info.get("id") or "").strip().lower()
        rep_note = ""
        if alliance_id:
            rep_score, rep_standing, working_char = adjust_faction_reputation(
                working_char, alliance_id, 10
            )
            rep_note = f" Standing with {alliance_name}: {rep_standing} ({rep_score:+d})."
        current_hex["cleared"] = True
        poison_note = (
            f" and purged {cleared_poison} poison affliction(s)"
            if cleared_poison > 0
            else ""
        )
        flavor_line = (
            f"Medics and envoys of {alliance_name} tend {explorer_name}'s wounds beside the camp fire, "
            f"sharing clean water and trail salves."
        )
        mechanics_line = (
            f"Alliance aid rolled 2d6={heal_roll}, restoring {healed_hp} HP "
            f"({new_hp}/{working_char.max_hp} HP){poison_note}.{rep_note}"
        )
        outcome = "aid_accepted"
        resolved_event = {
            "id": _event_id(generator),
            "event_type": "alliance",
            "title": f"Aid Received from {alliance_name}",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": flavor_line,
            "mechanics_line": mechanics_line,
            "resolved": True,
            "choices": [],
        }
    elif cleaned_choice == "trade_domars":
        if current_hex.get("cleared") and bool(pending.get("resolved")):
            raise ValueError("This trade encounter has already been resolved.")
        has_parley_bonus = bool(pending.get("parley_bonus"))
        domars_delta = (
            generator.randint(30, 70) if has_parley_bonus else generator.randint(15, 40)
        )
        working_char = working_char.model_copy(update={"domars": working_char.domars + domars_delta})
        working_char = _bump_campaign_stat(working_char, "domars_earned", domars_delta)
        alliance_info = pending.get("alliance") if isinstance(pending.get("alliance"), dict) else {}
        alliance_id = str(alliance_info.get("id") or "").strip().lower()
        rep_note = ""
        if alliance_id:
            rep_score, rep_standing, working_char = adjust_faction_reputation(
                working_char, alliance_id, 8
            )
            rep_note = f" Faction standing: {rep_standing} ({rep_score:+d})."
        current_hex["cleared"] = True
        rate_note = "at a favorable post-parley rate" if has_parley_bonus else ""
        flavor_line = (
            f"{explorer_name} swaps route bearings and salvaged fittings with {target_name}"
            f"{' ' + rate_note if rate_note else ''}, pocketing {domars_delta} stamped domars."
        )
        rate_tag = " (Favorable Parley Rate)" if has_parley_bonus else ""
        mechanics_line = (
            f"Wasteland trade completed{rate_tag}: +{domars_delta} domars "
            f"(Total: {working_char.domars}).{rep_note}"
        )
        outcome = "traded"
        resolved_event = {
            "id": _event_id(generator),
            "event_type": "alliance",
            "title": f"Salvage Trade (+{domars_delta} Domars){rate_tag}",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": flavor_line,
            "mechanics_line": mechanics_line,
            "resolved": True,
            "choices": [],
        }
    elif cleaned_choice == "slip_away":
        flavor_line = narrate_parley_or_evade(
            explorer_name,
            "evade",
            target_name,
            True,
            rng=generator,
        )
        outcome = "slipped_away"
        resolved_event = {
            "id": _event_id(generator),
            "event_type": "alliance",
            "title": f"Slipped Past {target_name}",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": flavor_line,
            "mechanics_line": f"{explorer_name} quietly disengaged without incident.",
            "resolved": True,
            "choices": [],
        }
    elif cleaned_choice in ("parley", "parley_alliance"):
        is_alliance_ctx = (
            cleaned_choice == "parley_alliance"
            or str(pending.get("event_type") or "").strip().lower() == "alliance"
        )
        offer_mod = 0
        boost_notes: list[str] = []
        if expedition.pop("mimicry_veil_active", False):
            offer_mod += 3
            boost_notes.append("+3 Mimicry Veil")
        diplo_boost = int(expedition.pop("diplomacy_boost", 0) or 0)
        if diplo_boost > 0:
            offer_mod += diplo_boost
            boost_notes.append(f"+{diplo_boost} Diplomacy Dose")
        if is_alliance_ctx:
            parley_next = int(expedition.pop("parley_bonus_next", 0) or 0)
            if parley_next > 0:
                offer_mod += parley_next
                boost_notes.append(f"+{parley_next} Comm Relay")
        reaction = roll_reaction(
            data,
            charisma=_clamp_attr(working_char.attributes.charisma),
            pc_type=working_char.character_type.value,
            npc_type="Humanoid",
            offer_modifier=offer_mod,
            rng=generator,
        )
        succeeded = int(reaction.get("clamped_roll", 7)) >= 7
        if boost_notes:
            reaction["field_boost_notes"] = boost_notes
        flavor_line = narrate_parley_or_evade(
            explorer_name,
            "parley",
            target_name,
            succeeded,
            rng=generator,
        )
        if succeeded:
            xp_res, working_char = award_experience(
                working_char,
                50,
                reason=f"Peaceful parley with {target_name}",
            )
            xp_awarded = int(xp_res["xp_awarded"])
            outcome = "parley_success"
            is_alliance_parley = (
                cleaned_choice == "parley_alliance"
                or str(pending.get("event_type") or "").strip().lower() == "alliance"
            )
            is_nemesis_event = bool(pending.get("is_nemesis") and pending.get("nemesis_id"))
            if is_nemesis_event:
                nem_res, working_char = resolve_nemesis_clash_outcome(
                    working_char,
                    str(pending["nemesis_id"]),
                    outcome="parley",
                    rng=generator,
                )
                expedition["nemesis_clashed_this_run"] = True
                intel_note = ""
                if nem_res.get("revealed_poi"):
                    rev_hex = _reveal_random_poi_hex(expedition, generator, prefer_vault=False)
                    if rev_hex is not None:
                        intel_note = (
                            f" Revealed POI: {rev_hex.get('landmark_name') or rev_hex.get('poi_label') or 'Sector Landmark'}!"
                        )
                resolved_event = {
                    "id": _event_id(generator),
                    "event_type": "encounter",
                    "is_nemesis": True,
                    "nemesis_id": pending["nemesis_id"],
                    "nemesis_result": nem_res,
                    "title": f"Nemesis Truce: {target_name}",
                    "terrain": terrain,
                    "terrain_label": terrain_lbl,
                    "hex_coord": hex_coord,
                    "day": day,
                    "watch": watch,
                    "watch_label": watch_label,
                    "flavor_line": f"{flavor_line} {nem_res['summary']}",
                    "mechanics_line": (
                        f"CH Reaction 2d6={reaction['raw_roll']} ({reaction['total_modifier']:+d}) -> "
                        f"{reaction['reaction']}. {nem_res['summary']}{intel_note} (+{xp_awarded} XP)."
                    ),
                    "resolved": True,
                    "choices": [],
                }
            elif is_alliance_parley:
                alliance_info = (
                    pending.get("alliance") if isinstance(pending.get("alliance"), dict) else {}
                )
                alliance_name = str(alliance_info.get("name") or target_name)
                alliance_id = str(alliance_info.get("id") or "").strip().lower()
                rep_note = ""
                if alliance_id:
                    rep_score, rep_standing, working_char = adjust_faction_reputation(
                        working_char, alliance_id, 15
                    )
                    rep_note = f" Standing -> {rep_standing} ({rep_score:+d})."
                    standing_meta = evaluate_alliance_standing(alliance_info, working_char)
                    lore_target = standing_meta.get("lore_id")
                    if lore_target:
                        unlocked_slate, lore_xp, working_char = discover_lore_entry(
                            working_char, lore_id=str(lore_target)
                        )
                        if unlocked_slate:
                            xp_awarded += lore_xp
                            rep_note += f" Unlocked Dossier: {unlocked_slate['title']}!"
                is_healers = "healer" in alliance_name.lower()
                aid_label = (
                    "Accept Healers Aid (2d6 HP & Cure Poison)"
                    if is_healers
                    else "Accept Alliance Aid (2d6 HP)"
                )
                resolved_event = {
                    **pending,
                    "id": _event_id(generator),
                    "event_type": "alliance",
                    "title": f"Parley Succeeded: {alliance_name}",
                    "terrain": terrain,
                    "terrain_label": terrain_lbl,
                    "hex_coord": hex_coord,
                    "day": day,
                    "watch": watch,
                    "watch_label": watch_label,
                    "flavor_line": (
                        f"{flavor_line} Impressed by your diplomacy, {alliance_name} opens "
                        "favorable barter terms and offers camp aid."
                    ),
                    "mechanics_line": (
                        f"CH Reaction 2d6={reaction['raw_roll']} ({reaction['total_modifier']:+d}) -> "
                        f"{reaction['reaction']}. Earned +{xp_awarded} XP and unlocked Favorable Trade (+30-70 Domars) & Aid!{rep_note}"
                    ),
                    "parley_bonus": True,
                    "resolved": False,
                    "choices": [
                        {
                            "id": "trade_domars",
                            "label": "Trade Salvage · Favorable Rate (+30-70 Domars)",
                            "style": "primary",
                        },
                        {"id": "accept_aid", "label": aid_label, "style": "secondary"},
                        {"id": "slip_away", "label": "Part Ways Peacefully", "style": "secondary"},
                    ],
                }
            else:
                if current_hex.get("poi") == "alliance_outpost":
                    current_hex["cleared"] = True
                resolved_event = {
                    "id": _event_id(generator),
                    "event_type": str(pending.get("event_type") or "encounter"),
                    "title": f"Parley Succeeded: {target_name}",
                    "terrain": terrain,
                    "terrain_label": terrain_lbl,
                    "hex_coord": hex_coord,
                    "day": day,
                    "watch": watch,
                    "watch_label": watch_label,
                    "flavor_line": flavor_line,
                    "mechanics_line": (
                        f"CH Reaction 2d6={reaction['raw_roll']} ({reaction['total_modifier']:+d}) -> "
                        f"{reaction['reaction']}. Peaceful resolution (+{xp_awarded} XP)."
                    ),
                    "resolved": True,
                    "choices": [],
                }
        else:
            outcome = "parley_failed"
            fail_choices: list[dict[str, str]] = []
            if pending.get("creature_slug"):
                fail_choices.append(
                    {"id": "fight_arena", "label": "Fight in Combat Arena", "style": "danger"}
                )
            fail_choices.append(
                {"id": "evade", "label": "Attempt Escape (DX Roll)", "style": "secondary"}
            )
            fail_action_hint = (
                f"{target_name} presses the threat — fight or attempt escape!"
                if pending.get("creature_slug")
                else f"{target_name} breaks off talks and closes in — attempt escape!"
            )
            resolved_event = {
                **pending,
                "id": _event_id(generator),
                "title": f"Parley Failed: {target_name}",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "flavor_line": flavor_line,
                "mechanics_line": (
                    f"CH Reaction 2d6={reaction['raw_roll']} ({reaction['total_modifier']:+d}) -> "
                    f"{reaction['reaction']}. {fail_action_hint}"
                ),
                "resolved": False,
                "choices": fail_choices,
            }
    elif cleaned_choice == "evade":
        if expedition.pop("mimicry_veil_active", False):
            dx_mod = int(working_char.modifiers.dx_to_hit_mod)
            evade_weather = int(weather_mods.get("evade_mod", 0))
            raw_roll = 12
            total = raw_roll + dx_mod + evade_weather
            succeeded = True
            weather_evade_note = " · Mimicry Veil auto-evade"
        else:
            dx_mod = int(working_char.modifiers.dx_to_hit_mod)
            evade_weather = int(weather_mods.get("evade_mod", 0))
            raw_roll = roll_dice(2, 6, rng=generator)
            total = raw_roll + dx_mod + evade_weather
            succeeded = total >= 7
            weather_evade_note = (
                f" {evade_weather:+d} {weather_label}" if evade_weather != 0 and weather_label else ""
            )
        flavor_line = narrate_parley_or_evade(
            explorer_name,
            "evade",
            target_name,
            succeeded,
            rng=generator,
        )
        if succeeded:
            xp_res, working_char = award_experience(
                working_char,
                25,
                reason=f"Evaded {target_name}",
            )
            xp_awarded = int(xp_res["xp_awarded"])
            outcome = "evade_success"
            nem_evade_note = ""
            nem_evade_res: dict[str, Any] | None = None
            if pending.get("is_nemesis") and pending.get("nemesis_id"):
                nem_evade_res, working_char = resolve_nemesis_clash_outcome(
                    working_char,
                    str(pending["nemesis_id"]),
                    outcome="fled",
                    rng=generator,
                )
                expedition["nemesis_clashed_this_run"] = True
                nem_evade_note = f" {nem_evade_res['summary']}"
            resolved_event = {
                "id": _event_id(generator),
                "event_type": str(pending.get("event_type") or "encounter"),
                "title": f"Evaded {target_name}",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "flavor_line": flavor_line,
                "mechanics_line": (
                    f"DX Evasion 2d6={raw_roll} ({dx_mod:+d}{weather_evade_note}) = {total} >= 7. "
                    f"Escaped cleanly (+{xp_awarded} XP).{nem_evade_note}"
                ),
                **({"is_nemesis": True, "nemesis_id": pending["nemesis_id"], "nemesis_result": nem_evade_res} if nem_evade_res else {}),
                "resolved": True,
                "choices": [],
            }
        else:
            outcome = "evade_failed"
            if pending.get("creature_slug"):
                resolved_event = {
                    **pending,
                    "id": _event_id(generator),
                    "title": f"Escape Blocked: {target_name}",
                    "terrain": terrain,
                    "terrain_label": terrain_lbl,
                    "hex_coord": hex_coord,
                    "day": day,
                    "watch": watch,
                    "watch_label": watch_label,
                    "flavor_line": flavor_line,
                    "mechanics_line": (
                        f"DX Evasion 2d6={raw_roll} ({dx_mod:+d}{weather_evade_note}) = {total} < 7. "
                        f"{target_name} cuts off your retreat — you must Fight in Combat Arena!"
                    ),
                    "resolved": False,
                    "choices": [
                        {"id": "fight_arena", "label": "Fight in Combat Arena", "style": "danger"}
                    ],
                }
            else:
                # Non-creature encounter (tribesmen) without Combat Arena statblock:
                # explorer scrambles away under parting fire (1d6 damage) so failure has stakes.
                graze_dmg = roll_dice(1, 6, rng=generator)
                new_hp = max(0, working_char.current_hp - graze_dmg)
                working_char = working_char.model_copy(update={"current_hp": new_hp})
                resolved_event = {
                    **pending,
                    "id": _event_id(generator),
                    "title": f"Rough Escape: {target_name}",
                    "terrain": terrain,
                    "terrain_label": terrain_lbl,
                    "hex_coord": hex_coord,
                    "day": day,
                    "watch": watch,
                    "watch_label": watch_label,
                    "flavor_line": (
                        f"{flavor_line} Taking a glancing hit while scrambling for cover, "
                        f"{explorer_name} finally breaks free."
                    ),
                    "mechanics_line": (
                        f"DX Evasion 2d6={raw_roll} ({dx_mod:+d}{weather_evade_note}) = {total} < 7. "
                        f"Took {graze_dmg} HP parting damage while breaking away (HP {new_hp}/{working_char.max_hp})."
                    ),
                    "resolved": True,
                    "choices": [],
                }
    elif cleaned_choice == "hijack_robot":
        robot_meta = pending.get("robot") if isinstance(pending.get("robot"), dict) else {}
        archetype = robot_meta.get("archetype") if isinstance(robot_meta.get("archetype"), dict) else {}
        robot_name_clean = str(
            pending.get("target_name")
            or pending.get("creature_name")
            or archetype.get("name")
            or pending.get("title")
            or "Robotic Unit"
        ).strip()
        robot_creature = {
            "name": robot_name_clean,
            "slug": pending.get("creature_slug") or archetype.get("id") or "hijacked-robot",
            "security_stage": pending.get("security_stage") or _infer_robot_archetype_stage(archetype),
            "source_data": archetype,
        }
        op_mode = str(pending.get("operational_mode") or "programmed")
        hijack_res, working_char = attempt_robot_hijack(
            working_char,
            robot_creature,
            operational_mode=op_mode,
            security_stage=int(robot_creature["security_stage"]),
            rng=generator,
        )
        if hijack_res["success"]:
            xp_res, working_char = award_experience(
                working_char, 150, reason=f"Hijacked {robot_name_clean}"
            )
            xp_awarded = int(xp_res["xp_awarded"])
            updated_inv, _ = _stack_inventory_item(
                working_char.inventory,
                "Chemical Energy Cell",
                notes="Salvaged power cell extracted from hijacked robotic unit.",
                quantity=1,
            )
            working_char = working_char.model_copy(update={"inventory": updated_inv})
            outcome = "hijack_success"
            post_choices: list[dict[str, str]] = []
            if hijack_res["can_recruit_companion"]:
                post_choices.append(
                    {
                        "id": "bind_hijacked_robot",
                        "label": "Bind Hijacked Robot as Companion",
                        "style": "primary",
                    }
                )
            post_choices.append(
                {"id": "dismiss", "label": "Salvage & Continue", "style": "secondary"}
            )
            resolved_event = {
                "id": _event_id(generator),
                "event_type": "robot_hijacked",
                "title": f"Robot Hijacked: {robot_name_clean}",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "flavor_line": hijack_res["flavor_line"],
                "mechanics_line": (
                    f"{hijack_res['mechanics_line']} Awarded +{xp_awarded} XP & +1 Chemical Energy Cell."
                ),
                "hijack_result": hijack_res,
                "hijacked_robot_creature": robot_creature,
                "resolved": not bool(hijack_res["can_recruit_companion"]),
                "choices": post_choices if hijack_res["can_recruit_companion"] else [],
            }
        else:
            outcome = "hijack_failed"
            fail_robot_choices = []
            if pending.get("creature_slug"):
                fail_robot_choices.append(
                    {"id": "fight_arena", "label": "Fight Robot in Combat Arena", "style": "danger"}
                )
            fail_robot_choices.append(
                {"id": "evade", "label": "Evade Sensors (DX Roll)", "style": "secondary"}
            )
            resolved_event = {
                **pending,
                "id": _event_id(generator),
                "title": f"Hijack Rejected: {robot_name_clean}",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "flavor_line": hijack_res["flavor_line"],
                "mechanics_line": hijack_res["mechanics_line"],
                "hijack_result": hijack_res,
                "resolved": False,
                "choices": fail_robot_choices,
            }
    elif cleaned_choice == "bind_hijacked_robot":
        hijacked_creature = pending.get("hijacked_robot_creature")
        if not isinstance(hijacked_creature, dict):
            raise ValueError("No hijacked robotic unit is waiting to be bound.")
        bound, working_char = recruit_hijacked_robot_as_companion(
            working_char, hijacked_creature
        )
        outcome = "hijacked_robot_bound"
        resolved_event = {
            "id": _event_id(generator),
            "event_type": "robot_hijacked",
            "title": f"Companion Bound: {bound['name']}",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": f"Override transponders lock cleanly — {bound['name']} now marches beside {explorer_name}!",
            "mechanics_line": f"Recruited {bound['name']} ({bound['max_hp']} HP, AC {bound['armor_class']}) as Companion Robot.",
            "companion": bound,
            "resolved": True,
            "choices": [],
        }
    elif cleaned_choice == "stage_override":
        clearance = (
            pending.get("clearance")
            if isinstance(pending.get("clearance"), dict)
            else evaluate_robot_clearance(working_char, 2)
        )
        if clearance.get("can_stand_down") or clearance.get("status") == "authorized":
            succeeded = True
            roll_detail = f"Stage {clearance.get('explorer_stage_id')} I.D. command authority accepted"
        else:
            ch_mod = int(working_char.modifiers.ch_reaction_mod)
            psh_bonus = 2 if clearance.get("is_psh") else 0
            override_weather = int(weather_mods.get("stage_override_mod", 0))
            raw_roll = roll_dice(2, 6, rng=generator)
            total = raw_roll + ch_mod + psh_bonus + override_weather
            succeeded = total >= 8
            weather_ov_note = (
                f" {override_weather:+d} {weather_label}" if override_weather != 0 and weather_label else ""
            )
            roll_detail = (
                f"Override roll 2d6={raw_roll} ({ch_mod + psh_bonus:+d}{weather_ov_note}) = {total} vs 8"
            )

        flavor_line = narrate_parley_or_evade(
            explorer_name,
            "stage_override",
            target_name,
            succeeded,
            rng=generator,
        )
        if succeeded:
            xp_res, working_char = award_experience(
                working_char,
                100,
                reason=f"Stage override on {target_name}",
            )
            xp_awarded = int(xp_res["xp_awarded"])
            outcome = "stage_override_success"
            resolved_event = {
                "id": _event_id(generator),
                "event_type": "robot",
                "title": f"Stage Override Accepted: {target_name}",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "flavor_line": flavor_line,
                "mechanics_line": f"{roll_detail}. Unit stands down (+{xp_awarded} XP).",
                "resolved": True,
                "choices": [],
            }
        else:
            outcome = "stage_override_failed"
            fail_robot_choices: list[dict[str, str]] = []
            if pending.get("creature_slug"):
                fail_robot_choices.append(
                    {"id": "fight_arena", "label": "Fight Robot in Combat Arena", "style": "danger"}
                )
            fail_robot_choices.append(
                {"id": "evade", "label": "Evade Sensors (DX Roll)", "style": "secondary"}
            )
            resolved_event = {
                **pending,
                "id": _event_id(generator),
                "title": f"Stage Override Rejected: {target_name}",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "flavor_line": flavor_line,
                "mechanics_line": f"{roll_detail}. Security unit remains on alert — fight or evade sensors!",
                "resolved": False,
                "choices": fail_robot_choices,
            }
    elif cleaned_choice in ("use_antidote", "use_cur_in"):
        use_cur_in = cleaned_choice == "use_cur_in"
        poison_int = pending.get("poison_intensity")
        hazard_id = pending.get("hazard_id")
        anti_res, working_char = apply_antidote_treatment(
            data,
            working_char,
            antidote_intensity=int(poison_int) if poison_int is not None else None,
            use_cur_in_dose=use_cur_in,
            hazard_id=str(hazard_id) if hazard_id else None,
            require_inventory=True,
            rng=generator,
        )
        flavor_line = narrate_antidote_treatment(
            explorer_name,
            succeeded=bool(anti_res.get("succeeded", False)),
            converted_damage=int(anti_res.get("converted_damage") or 0),
            matched=bool(anti_res.get("matched_intensity", True)),
            used_cur_in=bool(anti_res.get("used_cur_in", False)),
            rng=generator,
        )
        outcome = "cur_in_applied" if use_cur_in else "antidote_applied"
        resolved_event = {
            "id": _event_id(generator),
            "event_type": "medical",
            "title": "Cur-In Dose Administered" if use_cur_in else "Field Antidote Administered",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": flavor_line,
            "mechanics_line": str(anti_res["summary"]),
            "antidote_result": anti_res,
            "resolved": True,
            "choices": [],
        }
    elif cleaned_choice in _SIGNATURE_CHOICE_IDS:
        raw_choices = pending.get("choices") if isinstance(pending.get("choices"), list) else []
        chosen_meta = next(
            (c for c in raw_choices if isinstance(c, dict) and str(c.get("id") or "") == cleaned_choice),
            {},
        )
        source_name = str(chosen_meta.get("signature_source") or "Wasteland Talent")
        ev_kind = str(pending.get("event_type") or "vignette")
        meta_rng = random.Random(
            hash((int(expedition.get("seed") or 1978), day, watch, cur_q, cur_r, cleaned_choice))
        )

        if ev_kind == "vault_objective" and not expedition.get("objective_completed"):
            xp_res, working_char = award_experience(
                working_char,
                550,
                reason=f"Signature Vault breach ({source_name}) in {sector_name}",
            )
            xp_awarded = int(xp_res["xp_awarded"])
            domars_delta = generator.randint(35, 75)
            salvage = roll_salvage(rng=generator, data=data)
            if not salvage.get("matched_item"):
                random_art = roll_random_artifact(data, rng=generator)
                salvage = {
                    "roll": None,
                    "description": str(random_art["item"]["name"]),
                    "matched_item": random_art["item"],
                    "condition": random_art["condition"],
                    "mystery_image_url": random_art["mystery_image_url"],
                }
            updated_inv, inv_idx, relic_name = _store_salvage_in_inventory(
                working_char.inventory, salvage, source_label="Ancient Vault Relic"
            )
            working_char = working_char.model_copy(
                update={"inventory": updated_inv, "domars": working_char.domars + domars_delta}
            )
            working_char = _bump_campaign_stat(working_char, "vaults_breached", 1)
            working_char = _bump_campaign_stat(working_char, "domars_earned", domars_delta)
            slate, lore_xp, working_char = discover_lore_entry(
                working_char, lore_id="slate-vault-echoes", rng=meta_rng
            )
            xp_awarded += lore_xp
            current_hex["cleared"] = True
            current_hex["scavenged"] = True
            expedition["objective_completed"] = True
            outcome = "vault_breached"
            flavor_line = (
                f"Channeling {source_name}, {explorer_name} bypasses the jammed pre-Cataclysm bulkhead "
                f"in a flash of mastery — unlocking the inner Vault gallery and a side strongbox!"
            )
            lore_note = f" Unlocked Lore: {slate['title']}!" if slate else ""
            mechanics_line = (
                f"Signature Vault Breach ({source_name}): +{xp_awarded} XP, +{domars_delta} Domars, "
                f"and recovered {relic_name}.{lore_note}"
            )
            resolved_event = {
                "id": _event_id(generator),
                "event_type": "vault_objective",
                "title": f"Vault Mastered via {source_name}!",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "flavor_line": flavor_line,
                "mechanics_line": mechanics_line,
                "resolved": True,
                "salvage": salvage,
                "inventory_index": inv_idx,
                "relic_name": relic_name,
                "matched_item": salvage.get("matched_item"),
                "choices": [
                    {"id": "examine_lab", "label": "Examine Vault Relic in Artifact Lab", "style": "primary"},
                    {"id": "dismiss", "label": "Continue Exploring Sector", "style": "secondary"},
                ],
            }
        elif ev_kind == "medical_bunker":
            med_res, working_char = apply_advanced_medical_device(
                data, working_char, "rejuv_chamber", rng=generator
            )
            updated_inv, inv_idx = _stack_inventory_item(
                working_char.inventory,
                "Anti-Radiation Serum",
                notes="Recovered from hidden clinic locker via signature ability.",
                quantity=1,
            )
            working_char = working_char.model_copy(update={"inventory": updated_inv})
            xp_res, working_char = award_experience(
                working_char, 60, reason=f"Mastered Medical Bunker with {source_name}"
            )
            xp_awarded = int(xp_res["xp_awarded"])
            slate, lore_xp, working_char = discover_lore_entry(
                working_char, lore_id="slate-mutation-awakening", rng=meta_rng
            )
            xp_awarded += lore_xp
            current_hex["cleared"] = True
            current_hex["scavenged"] = True
            outcome = "signature_success"
            flavor_line = (
                f"Using {source_name}, {explorer_name} cycles the Rejuv-Chamber AND pops open the locked "
                "emergency pharmacy drawer behind the triage console!"
            )
            mechanics_line = (
                f"Signature Mastery ({source_name}): {med_res['summary']} Plus 1x Anti-Radiation Serum & +{xp_awarded} XP."
            )
            resolved_event = {
                "id": _event_id(generator),
                "event_type": "medical_bunker",
                "title": f"Clinic Mastered via {source_name}",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "flavor_line": flavor_line,
                "mechanics_line": mechanics_line,
                "resolved": True,
                "inventory_index": inv_idx,
                "choices": [],
            }
        elif ev_kind == "alliance":
            alliance_info = pending.get("alliance") if isinstance(pending.get("alliance"), dict) else {}
            alliance_name = str(alliance_info.get("name") or target_name)
            alliance_id = str(alliance_info.get("id") or "").strip().lower()
            xp_res, working_char = award_experience(
                working_char, 75, reason=f"Signature diplomacy ({source_name}) with {alliance_name}"
            )
            xp_awarded = int(xp_res["xp_awarded"])
            domars_delta = generator.randint(25, 55)
            working_char = working_char.model_copy(update={"domars": working_char.domars + domars_delta})
            rep_note = ""
            if alliance_id:
                rep_score, rep_standing, working_char = adjust_faction_reputation(
                    working_char, alliance_id, 20
                )
                rep_note = f" Standing -> {rep_standing} ({rep_score:+d})."
                standing_meta = evaluate_alliance_standing(alliance_info, working_char)
                if standing_meta.get("lore_id"):
                    slate, lore_xp, working_char = discover_lore_entry(
                        working_char, lore_id=str(standing_meta["lore_id"]), rng=meta_rng
                    )
                    if slate:
                        xp_awarded += lore_xp
                        rep_note += f" Unlocked: {slate['title']}!"
            revealed_hex = _reveal_random_poi_hex(expedition, meta_rng)
            reveal_note = (
                f" Marked {revealed_hex.get('landmark_name')} at ({revealed_hex['q']}, {revealed_hex['r']}) on your chart!"
                if revealed_hex
                else ""
            )
            current_hex["cleared"] = True
            outcome = "signature_success"
            flavor_line = (
                f"With an uncanny display of {source_name}, {explorer_name} reads the room instantaneously — "
                f"winning startled admiration from {alliance_name} envoys who share coin and secret bearings!"
            )
            mechanics_line = (
                f"Signature Diplomacy ({source_name}): +{xp_awarded} XP, +{domars_delta} Domars.{rep_note}{reveal_note}"
            )
            resolved_event = {
                "id": _event_id(generator),
                "event_type": "alliance",
                "title": f"Alliance Won via {source_name}",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "flavor_line": flavor_line,
                "mechanics_line": mechanics_line,
                "resolved": True,
                "choices": [],
            }
        else:
            xp_res, working_char = award_experience(
                working_char, 70, reason=f"Field mastery via {source_name}"
            )
            xp_awarded = int(xp_res["xp_awarded"])
            domars_delta = generator.randint(15, 40) if ev_kind in ("vignette", "radiation") else 0
            if domars_delta > 0:
                working_char = working_char.model_copy(
                    update={"domars": working_char.domars + domars_delta}
                )
            lore_note = ""
            if ev_kind in ("vignette", "radiation", "robot"):
                slate, lore_xp, working_char = discover_lore_entry(
                    working_char,
                    lore_id=pending.get("lore_id"),
                    terrain=terrain,
                    rng=meta_rng,
                )
                if slate:
                    xp_awarded += lore_xp
                    lore_note = f" Recovered Lore Slate: {slate['title']}!"
            revealed_hex = (
                _reveal_random_poi_hex(expedition, meta_rng)
                if ev_kind == "vignette" and meta_rng.random() < 0.55
                else None
            )
            reveal_note = (
                f" Scouted {revealed_hex.get('landmark_name')} at ({revealed_hex['q']}, {revealed_hex['r']})!"
                if revealed_hex
                else ""
            )
            outcome = "signature_success"
            flavor_line = (
                f"Drawing instinctively on {source_name}, {explorer_name} turns the wasteland hazard around "
                f"{target_name} into a clean triumph!"
            )
            coin_note = f", +{domars_delta} Domars" if domars_delta > 0 else ""
            mechanics_line = (
                f"Signature Field Mastery ({source_name}): resolved cleanly (+{xp_awarded} XP{coin_note}).{lore_note}{reveal_note}"
            )
            resolved_event = {
                "id": _event_id(generator),
                "event_type": ev_kind,
                "title": f"{source_name} Triumph!",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "flavor_line": flavor_line,
                "mechanics_line": mechanics_line,
                "resolved": True,
                "choices": [],
            }
    elif cleaned_choice in _VIGNETTE_CHOICE_IDS:
        vig_id = str(pending.get("vignette_id") or "")
        vig = VIGNETTE_BY_ID.get(vig_id) or {}
        meta_rng = random.Random(
            hash((int(expedition.get("seed") or 1978), day, watch, cur_q, cur_r, cleaned_choice))
        )
        attr_name = (
            str(vig.get("primary_attr") or "intelligence")
            if cleaned_choice == "vig_primary"
            else (
                str(vig.get("secondary_attr") or "dexterity")
                if cleaned_choice == "vig_secondary"
                else None
            )
        )
        reward_kind = (
            str(vig.get("primary_reward") or "lore_and_xp")
            if cleaned_choice == "vig_primary"
            else (
                str(vig.get("secondary_reward") or "domars_and_xp")
                if cleaned_choice == "vig_secondary"
                else str(vig.get("safe_reward") or "lore_and_xp")
            )
        )

        succeeded = True
        check_note = "Steady wasteland craft"
        if attr_name is not None:
            attr_val = int(getattr(working_char.attributes, attr_name, 11))
            attr_mod = max(-2, min(3, (attr_val - 10) // 2))
            raw_roll = roll_dice(2, 6, rng=generator)
            total = raw_roll + attr_mod
            succeeded = total >= 7
            short_attr = attr_name.replace("_", " ").title()
            check_note = f"{short_attr} check 2d6={raw_roll} ({attr_mod:+d}) = {total} vs 7"

        extra_choices: list[dict[str, Any]] = []
        extra_payload: dict[str, Any] = {}
        lore_id_hint = vig.get("lore_id") or pending.get("lore_id")

        if succeeded:
            outcome = "vignette_success"
            notes_parts: list[str] = [f"{check_note} -> SUCCESS!"]
            if reward_kind == "relic_and_lore":
                salvage = roll_salvage(rng=generator, data=data)
                if not salvage.get("matched_item"):
                    random_art = roll_random_artifact(data, rng=generator)
                    salvage = {
                        "roll": None,
                        "description": str(random_art["item"]["name"]),
                        "matched_item": random_art["item"],
                        "condition": random_art["condition"],
                        "mystery_image_url": random_art["mystery_image_url"],
                    }
                updated_inv, inv_idx, relic_name = _store_salvage_in_inventory(
                    working_char.inventory, salvage, source_label=str(vig.get("title") or "Wasteland Discovery")
                )
                working_char = working_char.model_copy(update={"inventory": updated_inv})
                extra_payload = {
                    "salvage": salvage,
                    "inventory_index": inv_idx,
                    "relic_name": relic_name,
                    "matched_item": salvage.get("matched_item"),
                }
                extra_choices = [
                    {"id": "examine_lab", "label": "Examine Relic in Artifact Lab", "style": "primary"},
                    {"id": "dismiss", "label": "Continue Expedition", "style": "secondary"},
                ]
                notes_parts.append(f"Recovered {relic_name}!")
            if "supplies" in reward_kind:
                sup_name = "Field Antidote" if meta_rng.random() < 0.55 else "Trail Rations"
                updated_inv, _ = _stack_inventory_item(
                    working_char.inventory,
                    sup_name,
                    notes=f"Acquired during {vig.get('title') or 'wasteland encounter'}.",
                    quantity=1,
                )
                working_char = working_char.model_copy(update={"inventory": updated_inv})
                notes_parts.append(f"Gained 1x {sup_name}.")
            if "curiosity" in reward_kind:
                cur_name = meta_rng.choice(
                    (
                        "Chrome toaster - good condition",
                        "Brass pocket compass - excellent condition",
                        "Ancient vinyl record - fair condition",
                        "Silver harmonica - good condition",
                    )
                )
                updated_inv, _ = _stack_inventory_item(
                    working_char.inventory,
                    cur_name,
                    notes="Pre-Collapse curiosity salvage. Appraise at Haven Outpost.",
                    quantity=1,
                )
                working_char = working_char.model_copy(update={"inventory": updated_inv})
                notes_parts.append(f"Pocketed curiosity: {cur_name}.")
            if "domars" in reward_kind:
                domars_delta = (
                    generator.randint(35, 70) if "high" in reward_kind else generator.randint(18, 42)
                )
                working_char = working_char.model_copy(
                    update={"domars": working_char.domars + domars_delta}
                )
                working_char = _bump_campaign_stat(working_char, "domars_earned", domars_delta)
                notes_parts.append(f"+{domars_delta} Domars.")
            if "heal" in reward_kind:
                heal_amt = roll_dice(1, 6, rng=generator) + 2
                old_hp = working_char.current_hp
                new_hp = min(working_char.max_hp, old_hp + heal_amt)
                working_char = working_char.model_copy(update={"current_hp": new_hp})
                notes_parts.append(f"Restored +{max(0, new_hp - old_hp)} HP ({new_hp}/{working_char.max_hp}).")
            if "reveal" in reward_kind:
                revealed = _reveal_random_poi_hex(
                    expedition, meta_rng, prefer_vault=(vig_id in ("shuttle_wreck", "think_tank_kiosk"))
                )
                if revealed:
                    notes_parts.append(
                        f"Charted {revealed.get('landmark_name')} at ({revealed['q']}, {revealed['r']})!"
                    )
            base_xp = 90 if reward_kind == "xp_and_lore" else (75 if cleaned_choice == "vig_primary" else 45)
            xp_res, working_char = award_experience(
                working_char, base_xp, reason=f"Resolved {vig.get('title') or 'wasteland discovery'}"
            )
            xp_awarded = int(xp_res["xp_awarded"])
            if "lore" in reward_kind or cleaned_choice == "vig_safe":
                slate, lore_xp, working_char = discover_lore_entry(
                    working_char, lore_id=str(lore_id_hint) if lore_id_hint else None, terrain=terrain, rng=meta_rng
                )
                if slate:
                    xp_awarded += lore_xp
                    notes_parts.append(f"Unlocked Lore Slate: {slate['title']}!")
            notes_parts.append(f"+{xp_awarded} XP.")
            raw_success_prose = str(vig.get("success_prose") or "").strip()
            flavor_line = (
                raw_success_prose.format(explorer=explorer_name)
                if raw_success_prose
                else (
                    f"{explorer_name} handles {vig.get('title') or 'the wasteland oddity'} with cool 2471 savvy, "
                    "walking away richer in lore, supplies, and hard-won frontier grit."
                )
            )
            mechanics_line = " ".join(notes_parts)
        else:
            outcome = "vignette_twist"
            scrape_dmg = roll_dice(1, 4, rng=generator)
            new_hp = max(1, working_char.current_hp - scrape_dmg)
            working_char = working_char.model_copy(update={"current_hp": new_hp})
            xp_res, working_char = award_experience(
                working_char, 25, reason=f"Survived mishap at {vig.get('title') or 'wasteland site'}"
            )
            xp_awarded = int(xp_res["xp_awarded"])
            slate, lore_xp, working_char = discover_lore_entry(
                working_char, lore_id=str(lore_id_hint) if lore_id_hint else None, terrain=terrain, rng=meta_rng
            )
            xp_awarded += lore_xp
            lore_bit = f" Still recovered Lore Slate: {slate['title']}." if slate else ""
            raw_twist_prose = str(vig.get("twist_prose") or "").strip()
            flavor_line = (
                raw_twist_prose.format(explorer=explorer_name)
                if raw_twist_prose
                else (
                    f"Sparks snap and rusted latches kick back! {explorer_name} leaps clear of "
                    f"{vig.get('title') or 'the Ancient contraption'} with minor bruises but a sharp lesson learned."
                )
            )
            mechanics_line = (
                f"{check_note} -> TWIST! Took {scrape_dmg} HP scrape (HP {new_hp}/{working_char.max_hp}), "
                f"earned +{xp_awarded} XP.{lore_bit}"
            )

        resolved_event = {
            **extra_payload,
            "id": _event_id(generator),
            "event_type": "vignette",
            "vignette_id": vig_id,
            "title": f"{vig.get('title') or 'Wasteland Oddity'} · {'Resolved' if succeeded else 'Close Call'}",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "scene_image": pending.get("scene_image") or resolve_scene_image(terrain, vignette_id=vig_id),
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": flavor_line,
            "mechanics_line": mechanics_line,
            "resolved": True,
            "choices": extra_choices,
        }
    else:
        # "dismiss"
        if has_blocking_encounter(expedition) is not None:
            raise ValueError(
                "Cannot dismiss an active encounter — resolve it via Fight, Parley, or Attempt Escape."
            )
        outcome = "dismissed"
        resolved_event = {
            **pending,
            "id": pending.get("id") or _event_id(generator),
            "title": str(pending.get("title") or f"Holding Position ({terrain_lbl})"),
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": str(
                pending.get("flavor_line")
                or f"{explorer_name} steadies pack and prepares for the next leg across {terrain_lbl}."
            ),
            "mechanics_line": str(pending.get("mechanics_line") or "Ready for next expedition move."),
            "resolved": True,
            "choices": [],
        }

    resolve_meta_rng = random.Random(
        hash((int(expedition.get("seed") or 1978), day, watch, cur_q, cur_r, cleaned_choice, "post"))
    )
    resolved_event = _attach_living_event_meta(
        resolved_event,
        target_hex=current_hex,
        character=working_char,
        expedition=expedition,
        meta_rng=resolve_meta_rng,
        include_signature_choice=False,
    )
    sync_sector_contract_progress(expedition)
    working_char = refresh_explorer_titles(working_char)

    expedition["pending_event"] = copy.deepcopy(resolved_event)
    updated_journal = working_char.campaign_journal
    if cleaned_choice != "dismiss":
        updated_journal = append_journal_entry(
            working_char,
            day=day,
            watch=watch,
            hex_coord=hex_coord,
            terrain=terrain,
            event_type=str(resolved_event.get("event_type") or "expedition"),
            title=str(resolved_event.get("title") or "Expedition Action"),
            flavor=str(resolved_event.get("flavor_line") or ""),
            mechanics=str(resolved_event.get("mechanics_line") or ""),
        )

    updated_character = refresh_explorer_titles(
        working_char.model_copy(
            deep=True,
            update={
                "expedition_state": expedition,
                "campaign_journal": updated_journal,
            },
        )
    )
    return (
        {
            "expedition": expedition,
            "event": resolved_event,
            "outcome": outcome,
            "xp_awarded": xp_awarded,
            "domars_delta": domars_delta,
            "signal_fragment_recovered": signal_fragment_recovered,
            "experience_status": get_experience_status(updated_character),
            "field_abilities": get_available_field_abilities(updated_character, expedition),
            **(
                {"rescue_completed_beacon_id": rescue_completed_beacon_id}
                if rescue_completed_beacon_id
                else {}
            ),
        },
        updated_character,
    )


def _finalize_expedition(
    character: CharacterSheet,
    *,
    reason: str | None = None,
    forced_outcome: str | None = None,
    custom_title: str | None = None,
    custom_flavor: str | None = None,
    custom_summary_prefix: str | None = None,
    rng: random.Random | None = None,
    data: GameData | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Shared finalization for normal expedition returns AND combat defeats.

    Auto-settles completed unclaimed contracts, records completed_sectors history,
    updates campaign_stats, stores a complete debrief in haven_state["last_debrief"],
    refreshes explorer titles, and clears expedition_state.
    """
    if not isinstance(character.expedition_state, dict):
        raise ValueError("Character does not have an active expedition to end.")

    generator = _resolve_rng(rng)
    working_char = character.model_copy(deep=True)
    expedition = ensure_expedition_living_fields(copy.deepcopy(working_char.expedition_state))
    sector_name = str(expedition.get("sector_name") or "the Gamma Sector")
    sector_profile = get_sector_profile(sector_name)
    sector_id = str(expedition.get("sector_id") or sector_profile["id"])
    day = max(1, int(expedition.get("day", 1)))
    watch = max(1, min(6, int(expedition.get("watch", 1))))
    steps_taken = max(0, int(expedition.get("steps_taken", 0)))
    objective_completed = bool(expedition.get("objective_completed", False))
    cur_q = int(expedition.get("current_q", 0))
    cur_r = int(expedition.get("current_r", 0))
    cur_hex = _find_hex(expedition, cur_q, cur_r)
    terrain = str((cur_hex or {}).get("terrain") or "clear")
    hex_coord = format_hex_coord(cur_q, cur_r)
    is_at_haven = (
        cur_q == 0
        and cur_r == 0
        and (cur_hex is None or str(cur_hex.get("poi") or "").strip().lower() == "settlement")
    )
    if not is_at_haven and is_explorer_in_stasis(working_char):
        working_char = working_char.model_copy(
            deep=True,
            update={
                "active_hazards": [
                    h
                    for h in working_char.active_hazards
                    if not (
                        isinstance(h, dict)
                        and str(h.get("kind") or "").strip().lower() == "stasis"
                    )
                ]
            },
        )

    # Auto-settle any completed, unclaimed Sector Contracts on return home or evac.
    contracts = sync_sector_contract_progress(expedition)
    contracts_settled: list[dict[str, Any]] = []
    contracts_domars = 0
    contracts_xp = 0
    end_camp_mods = get_active_campaign_modifiers(working_char)
    end_xp_mult = float(end_camp_mods["xp_mult"])
    for contract in contracts:
        if bool(contract.get("completed")) and not bool(contract.get("claimed")):
            contract["accepted"] = True
            contract["claimed"] = True
            base_domars = int(contract.get("reward_domars") or 0)
            r_domars = compute_effective_contract_domars(base_domars, working_char)
            r_xp = round(int(contract.get("reward_xp") or 0) * end_xp_mult)
            if r_domars > 0:
                working_char = working_char.model_copy(
                    update={"domars": min(MAX_CURRENCY_VALUE, working_char.domars + r_domars)}
                )
            if r_xp > 0:
                xp_res, working_char = award_experience(
                    working_char,
                    r_xp,
                    reason=f"Settled Haven contract on return: {contract.get('title', 'Contract')}",
                )
                r_xp = int(xp_res["xp_awarded"])
            contracts_domars += r_domars
            contracts_xp += r_xp
            contracts_settled.append(
                {
                    "id": str(contract.get("id") or ""),
                    "title": str(contract.get("title") or "Sector Contract"),
                    "reward_domars": r_domars,
                    "base_reward_domars": base_domars,
                    "bonus_domars": max(0, r_domars - base_domars),
                    "reward_xp": r_xp,
                }
            )

    hexes = expedition.get("hexes", [])
    hexes_charted = sum(1 for h in hexes if h.get("visited"))
    total_hexes = len(hexes)

    unidentified_relics_count = sum(
        int(item.quantity)
        for item in working_char.inventory
        if item.quantity > 0
        and (
            bool((item.relic_artifact_id or "").strip())
            or item.name.strip().lower().startswith("unidentified ancient relic")
            or "examine in artifact lab" in item.notes.lower()
        )
    )
    curiosities_count = 0
    curiosities_value = 0
    for item in working_char.inventory:
        if item.quantity <= 0:
            continue
        appraised = appraise_curiosity_item(item.name, item.notes)
        if appraised is not None:
            curiosities_count += int(item.quantity)
            curiosities_value += (
                compute_effective_curiosity_offer(int(appraised["offer_domars"]), working_char)
                * int(item.quantity)
            )

    explorer_name = working_char.name or "Explorer"
    comp, robot_name, _has_sensor, _has_med_patch = _get_companion_info(working_char)
    companion_needs_repair = False
    companion_repair_cost = 0
    if comp is not None:
        c_max = int(comp.get("max_hp") or comp.get("hp") or 1)
        c_cur = int(comp.get("current_hp") or comp.get("hp") or 0)
        s_max = int(comp.get("energy_screen_max_hp") or 0)
        s_cur = int(comp.get("energy_screen_hp") or 0)
        miss_hp = max(0, c_max - c_cur)
        miss_scr = max(0, s_max - s_cur)
        if miss_hp > 0 or miss_scr > 0:
            companion_needs_repair = True
            base_rep_cost = max(5, miss_hp * 2 + miss_scr)
            companion_repair_cost = compute_effective_robot_repair_cost(base_rep_cost, working_char)

    is_fallen = forced_outcome == "fallen_evac" or is_explorer_fallen(working_char)
    if forced_outcome is not None:
        outcome = forced_outcome
    else:
        outcome = (
            "vault_breached"
            if objective_completed
            else ("fallen_evac" if is_fallen else "returned_safe")
        )

    had_field_progress = bool(
        objective_completed
        or steps_taken > 0
        or outcome == "fallen_evac"
        or len(contracts_settled) > 0
    )

    boon_rewards: list[str] = []
    camp_mods = get_active_campaign_modifiers(working_char)
    if had_field_progress and has_active_campaign(working_char):
        if (outcome == "fallen_evac" or is_fallen) and camp_mods["evac_stabilization_active"]:
            stab_hp = max(int(working_char.current_hp), max(1, int(working_char.max_hp) // 4))
            cleaned_hazards = [
                h
                for h in working_char.active_hazards
                if isinstance(h, dict)
                and not bool(h.get("fatal"))
                and not bool(h.get("lethal_expired"))
                and str(h.get("note") or "").strip().lower() != "radiation_fatal"
            ]
            working_char = working_char.model_copy(
                update={"current_hp": stab_hp, "active_hazards": cleaned_hazards}
            )
            is_fallen = False
            boon_rewards.append(
                f"Med-Bay Rank 2+ emergency stabilization restored explorer to {stab_hp}/{working_char.max_hp} HP."
            )
        if camp_mods["ration_convoy_active"]:
            new_inv, _ = _stack_inventory_item(
                working_char.inventory,
                "Trail Rations",
                notes="Preserved wasteland travel rations (1 day).",
                quantity=1,
            )
            working_char = working_char.model_copy(update={"inventory": new_inv})
            boon_rewards.append("Automated Ration Convoy delivered +1 Trail Rations.")
        flood_bonus = int(camp_mods["floodplain_salvage_bonus_domars"])
        if flood_bonus > 0:
            allowed_bonus = min(flood_bonus, max(0, MAX_CURRENCY_VALUE - int(working_char.domars)))
            if allowed_bonus > 0:
                working_char = working_char.model_copy(
                    update={"domars": int(working_char.domars) + allowed_bonus}
                )
                working_char = _bump_campaign_stat(working_char, "domars_earned", allowed_bonus)
                boon_rewards.append(f"Submerged Cell Caches yielded +{allowed_bonus} bonus salvage Domars.")

    flavor_line = (
        custom_flavor
        if custom_flavor is not None
        else narrate_expedition_end(
            explorer_name,
            sector_name,
            objective_completed=objective_completed,
            days_elapsed=day,
            robot_name=robot_name,
            rng=generator,
        )
    )
    status_label = (
        "Vault objective breached"
        if outcome == "vault_breached"
        else ("Evacuated back to Haven clinic" if outcome == "fallen_evac" else "Returned safely to Haven Outpost")
    )
    reason_suffix = f" ({reason.strip()})" if (reason or "").strip() else ""
    contract_suffix = (
        f" Auto-settled {len(contracts_settled)} contract(s) for +{contracts_domars} Domars & +{contracts_xp} XP."
        if contracts_settled
        else ""
    )
    boon_suffix = f" {' '.join(boon_rewards)}" if boon_rewards else ""
    if custom_summary_prefix:
        summary = (
            f"{custom_summary_prefix}{contract_suffix}{boon_suffix} "
            "All XP, inventory, mutations, companion robot, and journal entries preserved."
        )
    elif not had_field_progress:
        summary = (
            f"Returned from the Haven perimeter of {sector_name} without venturing into the sector "
            f"(0 steps taken){reason_suffix}.{contract_suffix} "
            "All XP, inventory, mutations, companion robot, and journal entries preserved."
        )
    else:
        summary = (
            f"Expedition ended in {sector_name} after {day} day(s) and {steps_taken} step(s): "
            f"{status_label}{reason_suffix}.{contract_suffix}{boon_suffix} "
            "All XP, inventory, mutations, companion robot, and journal entries preserved."
        )
    title = (
        custom_title
        if custom_title is not None
        else (
            f"Expedition Completed: {sector_name}"
            if objective_completed
            else f"Returned from {sector_name}"
        )
    )

    exp_status = get_experience_status(working_char)
    completed_list = list(working_char.completed_sectors or [])
    if had_field_progress:
        completed_list.append(
            {
                "sector_id": sector_id,
                "sector_name": sector_name,
                "outcome": outcome,
                "days_elapsed": day,
                "steps_taken": steps_taken,
                "hexes_charted": hexes_charted,
                "objective_completed": objective_completed,
            }
        )
        completed_list = completed_list[-50:]
        working_char = _bump_campaign_stat(working_char, "expeditions_completed", 1)
    if contracts_domars > 0:
        working_char = _bump_campaign_stat(working_char, "domars_earned", contracts_domars)

    frontier_update: dict[str, Any] | None = None
    spine_update: dict[str, Any] | None = None
    updated_solo_campaign = None
    if has_active_campaign(working_char):
        active_campaign = get_active_campaign(working_char)
        if active_campaign is not None:
            if had_field_progress:
                active_campaign["campaign_day"] = max(1, int(active_campaign.get("campaign_day", 1))) + day
            active_campaign["campaign_revision"] = max(1, int(active_campaign.get("campaign_revision", 1))) + 1
            working_char = working_char.model_copy(deep=True, update={"solo_campaign": active_campaign})

            if objective_completed:
                if bool(active_campaign.get("is_endless")):
                    _, working_char = record_endless_vault_clear(
                        working_char,
                        str(expedition.get("expedition_id") or sector_id),
                        sector_id,
                    )
                else:
                    _, working_char = recover_signal_fragment(working_char, sector_id, sector_name)

            if had_field_progress:
                mem_res, working_char = record_expedition_in_frontier_memory(
                    working_char,
                    expedition,
                    objective_completed=objective_completed,
                    outcome=outcome,
                )
                vault_faction_id = str(expedition.get("vault_faction_id") or "").strip().lower() or None
                if not vault_faction_id:
                    for hx in expedition.get("hexes", []):
                        if hx.get("poi") == "vault_objective":
                            dp = hx.get("delve_progress") if isinstance(hx.get("delve_progress"), dict) else {}
                            vf = str(dp.get("faction_id") or "").strip().lower()
                            if vf:
                                vault_faction_id = vf
                                break
                clock_changes, working_char = advance_faction_clocks_after_expedition(
                    working_char,
                    sector_id=sector_id,
                    objective_completed=objective_completed,
                    vault_faction_id=vault_faction_id,
                    rng=generator,
                )
                new_world_events = list(mem_res.get("new_world_events") or [])
                for cc in clock_changes:
                    if isinstance(cc.get("world_event"), dict):
                        new_world_events.append(cc["world_event"])
                nemesis_movements, working_char = advance_nemeses_after_expedition(
                    working_char,
                    last_sector_id=sector_id,
                    rng=generator,
                )
                frontier_update = {
                    "sector_memory": mem_res.get("sector_memory"),
                    "boon_unlocked_now": bool(mem_res.get("boon_unlocked_now")),
                    "clock_changes": clock_changes,
                    "new_world_events": new_world_events,
                    "boon_rewards": boon_rewards,
                    "nemesis_movements": nemesis_movements,
                }
            spine_sync, working_char = sync_campaign_spine_progress(working_char)
            s_stat = get_campaign_spine_status(working_char)
            if s_stat is not None:
                spine_update = {
                    "act": s_stat["act"],
                    "act_title": s_stat["act_title"],
                    "fragments_count": s_stat["fragments_count"],
                    "fragments_needed": s_stat["fragments_needed"],
                    "omega_clearance": s_stat["omega_clearance"],
                    "finale_vault_cleared": s_stat["finale_vault_cleared"],
                    "act_advanced": bool(spine_sync.get("act_advanced")),
                    "new_act": spine_sync.get("new_act"),
                }
            updated_solo_campaign = copy.deepcopy(working_char.solo_campaign)

    companion_bond_update: dict[str, Any] | None = None
    if had_field_progress:
        companion_bond_update, working_char = award_companion_bond_xp(
            working_char,
            25,
            reason=f"Returned from {sector_name}",
            increment_expeditions=1,
        )

    debrief: dict[str, Any] = {
        "sector_id": sector_id,
        "sector_name": sector_name,
        "outcome": outcome,
        "had_field_progress": had_field_progress,
        "days_elapsed": day,
        "steps_taken": steps_taken,
        "hexes_charted": hexes_charted,
        "total_hexes": total_hexes,
        "objective_completed": objective_completed,
        "contracts_settled": contracts_settled,
        "contracts_domars": contracts_domars,
        "contracts_xp": contracts_xp,
        "unidentified_relics_count": unidentified_relics_count,
        "curiosities_count": curiosities_count,
        "curiosities_value": curiosities_value,
        "pending_milestones": int(exp_status.get("pending_count", 0)),
        "hp_current": int(working_char.current_hp),
        "hp_max": int(working_char.max_hp),
        "needs_healing": int(working_char.current_hp) < int(working_char.max_hp) or is_fallen,
        "is_fallen": is_fallen,
        "companion_needs_repair": companion_needs_repair,
        "companion_repair_cost": companion_repair_cost,
        "companion_bond_update": companion_bond_update,
        "narrative": flavor_line,
        "completed_sectors_count": len(completed_list),
        "acknowledged": False,
        "frontier_update": frontier_update,
        "spine_update": spine_update,
    }

    exp_vehicle = get_active_vehicle(working_char, expedition=expedition)
    if isinstance(exp_vehicle, dict) and isinstance(expedition.get("active_vehicle"), dict):
        exp_vehicle["shield_hp"] = int(exp_vehicle["max_shield_hp"])
        working_char = sync_vehicle_into_character(working_char, exp_vehicle)

    haven_state = copy.deepcopy(working_char.haven_state) if isinstance(working_char.haven_state, dict) else {}
    haven_state["last_debrief"] = debrief

    updated_journal = append_journal_entry(
        working_char,
        day=day,
        watch=watch,
        hex_coord=hex_coord,
        terrain=terrain,
        event_type="expedition_end",
        title=title,
        flavor=flavor_line,
        mechanics=summary,
    )
    update_fields: dict[str, Any] = {
        "expedition_state": None,
        "completed_sectors": completed_list,
        "haven_state": haven_state,
        "campaign_journal": updated_journal,
    }
    if updated_solo_campaign is not None:
        update_fields["solo_campaign"] = updated_solo_campaign

    updated_character = refresh_explorer_titles(
        working_char.model_copy(deep=True, update=update_fields)
    )
    haven_snapshot = get_haven_outpost_state(data, updated_character, rng=generator)
    cancelled_beacon_id = str(expedition.get("distress_beacon_id") or "").strip() or None
    return (
        {
            "ended": True,
            "sector_name": sector_name,
            "days_elapsed": day,
            "steps_taken": steps_taken,
            "objective_completed": objective_completed,
            "contracts_settled": contracts_settled,
            "debrief": debrief,
            "haven": haven_snapshot,
            "flavor_line": flavor_line,
            "summary": summary,
            "experience_status": get_experience_status(updated_character),
            **({"cancelled_beacon_id": cancelled_beacon_id} if cancelled_beacon_id else {}),
        },
        updated_character,
    )


def end_expedition(
    character: CharacterSheet,
    *,
    reason: str | None = None,
    rng: random.Random | None = None,
    data: GameData | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Exit the active sector map, auto-settle completed contracts, and store a rich Haven debrief."""
    return _finalize_expedition(
        character,
        reason=reason,
        rng=rng,
        data=data,
    )


def record_expedition_combat_return(
    character: CharacterSheet,
    *,
    outcome: str,
    creature_name: str = "wasteland foe",
    xp_awarded: int = 0,
    expedition_id: str | None = None,
    encounter_id: str | None = None,
    combat_id: str | None = None,
    rng: random.Random | None = None,
    data: GameData | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Resolve an expedition-wrapped Combat Arena outcome and sync map state cleanly."""
    normalized = (outcome or "").strip().lower()
    if normalized not in ("victory", "fled", "defeat"):
        raise ValueError(f"Unsupported combat return outcome {outcome!r}; expected victory, fled, or defeat.")

    req_exp_id = (expedition_id or "").strip()
    req_enc_id = (encounter_id or "").strip()
    req_combat_id = (combat_id or "").strip()

    if not isinstance(character.expedition_state, dict):
        if req_exp_id:
            raise ExpeditionConflictError(
                "Stale combat return: this expedition is no longer active."
            )
        return (
            {
                "outcome": normalized,
                "expedition_ended": False,
                "expedition": None,
                "flavor_line": "",
                "summary": "No active expedition to update.",
                "experience_status": get_experience_status(character),
            },
            character.model_copy(deep=True),
        )

    generator = _resolve_rng(rng)
    expedition = ensure_expedition_living_fields(copy.deepcopy(character.expedition_state))
    active_exp_id = str(expedition.get("expedition_id") or "").strip()
    if req_exp_id and active_exp_id != req_exp_id:
        raise ExpeditionConflictError(
            "Stale combat return: expedition_id does not match the active expedition."
        )

    resolved_combat_ids = [str(x) for x in (expedition.get("resolved_combat_ids") or []) if x]
    if req_combat_id and req_combat_id in resolved_combat_ids:
        raise ExpeditionConflictError(
            "This combat outcome has already been recorded on the active expedition."
        )

    resolved_encounter_ids = [str(x) for x in (expedition.get("resolved_encounter_ids") or []) if x]
    if req_enc_id and req_enc_id in resolved_encounter_ids:
        raise ExpeditionConflictError(
            "This expedition encounter has already been resolved."
        )

    pending = expedition.get("pending_event")
    if not _is_combat_eligible_event(pending):
        raise ExpeditionConflictError(
            "No active combat encounter is pending on this expedition (it may already be resolved or belongs to a non-combat event)."
        )
    assert isinstance(pending, dict)
    pending_id = str(pending.get("id") or "").strip()
    if req_enc_id and pending_id and pending_id != req_enc_id:
        raise ExpeditionConflictError(
            "Stale combat return: encounter_id does not match the active pending encounter."
        )

    sector_name = str(expedition.get("sector_name") or "the Gamma Sector")
    day = max(1, int(expedition.get("day", 1)))
    watch = max(1, min(6, int(expedition.get("watch", 1))))
    watch_label = WATCH_LABELS.get(watch, "Morning")
    cur_q = int(expedition.get("current_q", 0))
    cur_r = int(expedition.get("current_r", 0))
    cur_hex = _find_hex(expedition, cur_q, cur_r)
    terrain = str((cur_hex or {}).get("terrain") or "clear")
    terrain_lbl = _terrain_label(terrain)
    hex_coord = format_hex_coord(cur_q, cur_r)
    explorer_name = character.name or "Explorer"
    foe = (creature_name or "").strip() or "wasteland foe"

    is_nemesis_pending = bool(pending.get("is_nemesis") and pending.get("nemesis_id"))
    nemesis_id_pending = str(pending.get("nemesis_id") or "").strip().lower()

    if normalized == "defeat":
        defeat_char = character
        nemesis_defeat_res: dict[str, Any] | None = None
        if is_nemesis_pending and nemesis_id_pending:
            nemesis_defeat_res, defeat_char = resolve_nemesis_clash_outcome(
                defeat_char,
                nemesis_id_pending,
                outcome="defeat",
                rng=generator,
            )
        flavor_line = (
            f"{explorer_name} fell in combat against {foe} in {sector_name} and was dragged back "
            "to Haven Outpost for emergency stabilization."
        )
        fin_res, updated_character = _finalize_expedition(
            defeat_char,
            forced_outcome="fallen_evac",
            custom_title=f"Fallen in Combat: {foe}",
            custom_flavor=flavor_line,
            custom_summary_prefix=f"Defeated by {foe} in {sector_name}. Expedition ended.",
            rng=generator,
            data=data,
        )
        return (
            {
                "outcome": "defeat",
                "expedition_ended": True,
                "expedition": None,
                "contracts_settled": fin_res["contracts_settled"],
                "debrief": fin_res["debrief"],
                "haven": fin_res["haven"],
                "flavor_line": fin_res["flavor_line"],
                "summary": fin_res["summary"],
                "experience_status": fin_res["experience_status"],
                **({"nemesis_result": nemesis_defeat_res} if nemesis_defeat_res is not None else {}),
                **(
                    {"cancelled_beacon_id": fin_res["cancelled_beacon_id"]}
                    if fin_res.get("cancelled_beacon_id")
                    else {}
                ),
            },
            updated_character,
        )

    if req_combat_id:
        resolved_combat_ids.append(req_combat_id)
    encounter_token = pending_id or req_enc_id
    if encounter_token and encounter_token not in resolved_encounter_ids:
        resolved_encounter_ids.append(encounter_token)
    expedition["resolved_combat_ids"] = resolved_combat_ids[-50:]
    expedition["resolved_encounter_ids"] = resolved_encounter_ids[-50:]

    active_delve = expedition.get("active_delve")
    if isinstance(active_delve, dict) and isinstance(active_delve.get("pending_guardian_combat"), dict):
        return resolve_delve_guardian_combat_return(
            data,
            character,
            expedition,
            outcome=normalized,
            creature_name=foe,
            xp_awarded=int(xp_awarded or 0),
            rng=generator,
        )

    working_return_char = character
    rescue_completed_beacon_id: str | None = None
    rm_active = expedition.get("rescue_mission")
    is_rescue_pending = bool(
        pending.get("is_rescue_encounter")
        and (
            pending.get("beacon_id")
            or (isinstance(rm_active, dict) and not rm_active.get("completed"))
        )
    )
    rescue_beacon_id_pending = str(
        pending.get("beacon_id")
        or (rm_active.get("beacon_id") if isinstance(rm_active, dict) else "")
        or ""
    ).strip()

    nemesis_result: dict[str, Any] | None = None
    if is_nemesis_pending and nemesis_id_pending:
        nemesis_result, working_return_char = resolve_nemesis_clash_outcome(
            working_return_char,
            nemesis_id_pending,
            outcome=normalized,
            rng=generator,
        )
        expedition["nemesis_clashed_this_run"] = True

    if normalized == "victory" and is_rescue_pending and rescue_beacon_id_pending:
        if isinstance(rm_active, dict):
            rm_active["completed"] = True
        if cur_hex is not None:
            cur_hex["cleared"] = True
        rescue_completed_beacon_id = rescue_beacon_id_pending
        fallen_name = str(
            pending.get("fallen_char_name")
            or (rm_active.get("fallen_char_name") if isinstance(rm_active, dict) else "Survivor")
        )
        xp_part = f" (+{int(xp_awarded)} XP)" if int(xp_awarded or 0) > 0 else ""
        title = f"Rescue Victory: {fallen_name} Extracted!"
        flavor_line = (
            f"With {foe} driven off from {terrain_lbl}, {explorer_name} pops the survival pod "
            f"and clears {fallen_name} for immediate Broken Spindle extraction!"
        )
        summary = (
            f"Defeated {foe} guarding the SOS beacon{xp_part}. "
            f"{fallen_name} evacuated safely to Haven Outpost!"
        )
    elif nemesis_result is not None:
        title = str(nemesis_result["headline"])
        summary = str(nemesis_result["summary"])
        flavor_line = (
            f"{explorer_name} clashes fiercely with {foe} over {terrain_lbl}. {summary}"
        )
    elif normalized == "victory":
        xp_part = f" (+{int(xp_awarded)} XP)" if int(xp_awarded or 0) > 0 else ""
        title = f"Combat Victory: {foe}"
        flavor_line = (
            f"Dust settles over {terrain_lbl} as {explorer_name} stands victorious over {foe}, "
            "securing the trail ahead."
        )
        summary = f"Defeated {foe} in the Combat Arena{xp_part}. Sector trail cleared."
    else:
        title = f"Fled from {foe}"
        flavor_line = narrate_parley_or_evade(explorer_name, "evade", foe, True, rng=generator)
        summary = (
            f"Disengaged from {foe} and retreated back onto the {sector_name} chart "
            f"(HP {working_return_char.current_hp}/{working_return_char.max_hp} saved)."
        )

    resolved_event = {
        "id": _event_id(generator),
        "event_type": "combat_return",
        "title": title,
        "terrain": terrain,
        "terrain_label": terrain_lbl,
        "scene_image": (
            HOMECOMING_VICTORY_SCENE_IMAGE
            if rescue_completed_beacon_id
            else resolve_scene_image(terrain, poi=(cur_hex or {}).get("poi"))
        ),
        "landmark_name": (cur_hex or {}).get("landmark_name") or terrain_lbl,
        "hex_coord": hex_coord,
        "day": day,
        "watch": watch,
        "watch_label": watch_label,
        "flavor_line": flavor_line,
        "mechanics_line": summary,
        "resolved": True,
        "choices": [],
        **({"is_nemesis": True, "nemesis_id": nemesis_id_pending, "nemesis_result": nemesis_result} if nemesis_result is not None else {}),
    }
    combat_meta_rng = random.Random(hash((int(expedition.get("seed") or 1978), day, watch, "combat-ret")))
    banter = generate_companion_banter(working_return_char, "combat", terrain=terrain, rng=combat_meta_rng)
    if banter:
        resolved_event["companion_banter"] = banter
    expedition["pending_event"] = resolved_event

    updated_journal = append_journal_entry(
        working_return_char,
        day=day,
        watch=watch,
        hex_coord=hex_coord,
        terrain=terrain,
        event_type="combat_return",
        title=title,
        flavor=flavor_line,
        mechanics=summary,
    )
    updated_character = refresh_explorer_titles(
        working_return_char.model_copy(
            deep=True,
            update={
                "expedition_state": expedition,
                "campaign_journal": updated_journal,
            },
        )
    )
    return (
        {
            "outcome": normalized,
            "expedition_ended": False,
            "expedition": expedition,
            "event": resolved_event,
            "flavor_line": flavor_line,
            "summary": summary,
            "experience_status": get_experience_status(updated_character),
            **({"nemesis_result": nemesis_result} if nemesis_result is not None else {}),
            **(
                {"rescue_completed_beacon_id": rescue_completed_beacon_id}
                if rescue_completed_beacon_id
                else {}
            ),
        },
        updated_character,
    )


# ---------------------------------------------------------------------------
# Living Haven Outpost Hub & Campfire Roleplay Beats
# ---------------------------------------------------------------------------


def _hex_compass_direction(from_q: int, from_r: int, to_q: int, to_r: int) -> str:
    """Compute a crisp 8-way compass direction on an axial pointy-top hex grid."""
    import math

    dx = math.sqrt(3) * ((to_q - from_q) + (to_r - from_r) / 2.0)
    dy = 1.5 * (to_r - from_r)
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return "here"
    angle = math.degrees(math.atan2(dy, dx))
    # Screen coordinates: +x East, +y South
    dirs = ("East", "Southeast", "South", "Southwest", "West", "Northwest", "North", "Northeast")
    idx = int(((angle + 360.0 + 22.5) % 360.0) // 45.0)
    return dirs[idx % 8]


def get_haven_outpost_state(
    data: GameData | None,
    character: CharacterSheet,
    *,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Return Haven Outpost NPCs, rumors, contracts, supplies, curiosities, readiness, and debrief."""
    gen = _resolve_rng(rng)

    expedition = (
        ensure_expedition_living_fields(copy.deepcopy(character.expedition_state))
        if isinstance(character.expedition_state, dict)
        else None
    )
    in_active_expedition = expedition is not None
    at_haven = True
    contracts: list[dict[str, Any]] = []
    unrevealed_pois = 0
    if expedition is not None:
        cur_hex = _find_hex(
            expedition, int(expedition.get("current_q", 0)), int(expedition.get("current_r", 0))
        )
        at_haven = bool(cur_hex and cur_hex.get("poi") == "settlement")
        contracts = sync_sector_contract_progress(expedition)
        unrevealed_pois = sum(
            1
            for h in expedition.get("hexes", [])
            if h.get("poi") and h.get("poi") != "settlement" and not h.get("visited") and not h.get("rumored")
        )

    npcs: list[dict[str, Any]] = []
    for npc in HAVEN_NPCS:
        greeting = build_npc_contextual_greeting(
            npc, character, expedition=expedition, rng=gen
        )
        npcs.append(
            {
                "id": npc["id"],
                "short_id": npc["short_id"],
                "name": npc["name"],
                "role": npc["role"],
                "glyph": npc["glyph"],
                "portrait_url": npc["portrait_url"],
                "greeting": greeting,
                "rumor_hint": npc["rumor_hint"],
            }
        )

    camp_mods = get_active_campaign_modifiers(character)
    enriched_contracts: list[dict[str, Any]] = []
    for c in contracts:
        cc = dict(c)
        base_r = int(cc.get("reward_domars") or 0)
        eff_r = compute_effective_contract_domars(base_r, character)
        cc["base_reward_domars"] = base_r
        cc["effective_reward_domars"] = eff_r
        cc["bonus_domars"] = max(0, eff_r - base_r)
        enriched_contracts.append(cc)

    curiosities: list[dict[str, Any]] = []
    unidentified_relics: list[dict[str, Any]] = []
    for idx, item in enumerate(character.inventory):
        if item.quantity <= 0:
            continue
        low_name = item.name.strip().lower()
        low_notes = item.notes.strip().lower()
        if low_name.startswith("unidentified ancient relic") or "examine in artifact lab" in low_notes:
            unidentified_relics.append(
                {
                    "inventory_index": idx,
                    "name": item.name,
                    "notes": item.notes,
                    "quantity": int(item.quantity),
                }
            )
            continue
        appraised = appraise_curiosity_item(item.name, item.notes)
        if appraised is not None:
            base_offer = int(appraised["offer_domars"])
            eff_offer = compute_effective_curiosity_offer(base_offer, character)
            curiosities.append(
                {
                    "inventory_index": idx,
                    "quantity": item.quantity,
                    **appraised,
                    "base_offer_domars": base_offer,
                    "offer_domars": eff_offer,
                }
            )

    total_curiosity_value = sum(
        int(c["offer_domars"]) * int(c["quantity"]) for c in curiosities
    )

    comp = get_active_companion_robot(character)
    companion_repair: dict[str, Any] | None = None
    if comp is not None:
        max_hp = int(comp.get("max_hp") or comp.get("hp") or 1)
        cur_hp = int(comp.get("current_hp") or comp.get("hp") or 0)
        scr_max = int(comp.get("energy_screen_max_hp") or 0)
        scr_cur = int(comp.get("energy_screen_hp") or 0)
        miss_hp = max(0, max_hp - cur_hp)
        miss_scr = max(0, scr_max - scr_cur)
        base_comp_cost = max(5, miss_hp * 2 + miss_scr) if (miss_hp > 0 or miss_scr > 0) else 0
        eff_comp_cost = compute_effective_robot_repair_cost(base_comp_cost, character)
        companion_repair = {
            "name": str(comp.get("name") or "Companion Robot"),
            "needs_repair": (miss_hp > 0 or miss_scr > 0),
            "missing_hp": miss_hp,
            "missing_screen": miss_scr,
            "base_cost_domars": base_comp_cost,
            "cost_domars": eff_comp_cost,
        }

    active_hazards = [h for h in character.active_hazards if isinstance(h, dict)]
    pending_mutations = [
        h for h in active_hazards if str(h.get("kind") or "").strip().lower() == "pending_mutation"
    ]
    fallen = is_explorer_fallen(character)
    medical_status = {
        "current_hp": int(character.current_hp),
        "max_hp": int(character.max_hp),
        "is_fallen": fallen,
        "needs_healing": int(character.current_hp) < int(character.max_hp) or fallen,
        "active_hazards": active_hazards,
        "active_hazard_count": len(active_hazards),
        "pending_mutations": pending_mutations,
        "pending_mutation_count": len(pending_mutations),
        "rest_cost_domars": 10 if bool(camp_mods.get("harsh_wastes")) else 0,
        "base_rejuv_cost_domars": 50,
        "rejuv_cost_domars": int(camp_mods["rejuv_cost_domars"]),
    }

    effective_supplies: list[dict[str, Any]] = []
    for s in HAVEN_SUPPLIES:
        base_s = int(s["cost_domars"])
        eff_s = compute_effective_supply_cost(base_s, str(s["id"]), character)
        effective_supplies.append(
            {
                **dict(s),
                "base_cost_domars": base_s,
                "cost_domars": eff_s,
            }
        )

    exp_status = get_experience_status(character)
    has_weapon = len(character.equipped_weapons) > 0
    has_armor = character.equipped_armor is not None
    hp_pct = int(round((int(character.current_hp) / max(1, int(character.max_hp))) * 100))
    haven_state = character.haven_state if isinstance(character.haven_state, dict) else {}
    explorer_flags = extract_permanent_explorer_flags(character)
    starter_kit_available = not bool(explorer_flags.get("starter_kit_claimed"))
    campaign_active = has_active_campaign(character)
    active_campaign = get_active_campaign(character) if campaign_active else None
    campaign_summary = get_campaign_summary(character)
    haven_upgrades = get_haven_upgrade_ranks(character)
    haven_prosperity = (
        copy.deepcopy(active_campaign["haven_prosperity"])
        if active_campaign is not None
        else compute_haven_prosperity({})
    )
    pending_milestones = int(exp_status.get("pending_count", 0))

    prep_hints: list[str] = []
    if fallen or hp_pct < 65:
        prep_hints.append("rest at Doc Vex's clinic")
    if not has_weapon:
        prep_hints.append("equip a weapon")
    if unidentified_relics:
        prep_hints.append(f"identify {len(unidentified_relics)} relic(s) in the Artifact Lab")
    if curiosities:
        prep_hints.append(f"sell {len(curiosities)} curiosity item(s) to Old Rustjaw")
    if pending_milestones > 0:
        prep_hints.append(f"claim {pending_milestones} XP milestone(s)")
    if companion_repair and companion_repair.get("needs_repair"):
        prep_hints.append(f"repair {companion_repair['name']}")

    readiness = {
        "ready": len(prep_hints) == 0,
        "has_weapon": has_weapon,
        "has_armor": has_armor,
        "hp_pct": hp_pct,
        "has_companion": comp is not None,
        "unidentified_relics": len(unidentified_relics),
        "curiosities_count": len(curiosities),
        "pending_milestones": pending_milestones,
        "active_hazards": len(active_hazards),
        "starter_kit_available": starter_kit_available,
        "summary": (
            "Ready for the frontier — pack checked and steel sharp."
            if not prep_hints
            else "Before marching out: " + ", ".join(prep_hints[:3]) + "."
        ),
    }

    last_debrief = (
        copy.deepcopy(haven_state.get("last_debrief"))
        if isinstance(haven_state.get("last_debrief"), dict)
        else None
    )

    return {
        "has_active_campaign": campaign_active,
        "campaign": campaign_summary,
        "spine_status": get_campaign_spine_status(character),
        "haven_upgrades": haven_upgrades,
        "haven_prosperity": haven_prosperity,
        "facility_catalog": get_haven_facility_catalog(character),
        "faction_clocks": get_faction_clocks_view(character),
        "frontier_memory": get_frontier_memory_view(character),
        "siege_status": get_haven_siege_status(character),
        "nemeses": get_campaign_nemeses_view(character),
        "at_haven": at_haven,
        "in_active_expedition": in_active_expedition,
        "can_enter_haven": at_haven,
        "scene_image": resolve_haven_scene_image(int(haven_prosperity.get("tier", 0))),
        "base_rumor_cost_domars": HAVEN_RUMOR_COST_DOMARS,
        "rumor_cost_domars": int(camp_mods["rumor_cost_domars"]),
        "unrevealed_rumors_available": unrevealed_pois,
        "npcs": npcs,
        "contracts": enriched_contracts,
        "supplies": effective_supplies,
        "curiosities": curiosities,
        "total_curiosity_value": total_curiosity_value,
        "unidentified_relics": unidentified_relics,
        "companion_repair": companion_repair,
        "can_recruit_companion": comp is None,
        "medical_status": medical_status,
        "readiness": readiness,
        "last_debrief": last_debrief,
        "frontier_bulletin": build_frontier_bulletin(data, character, expedition=expedition),
        "explorer_domars": character.domars,
        "logistics": build_logistics_status(character),
        "motor_pool": get_motor_pool_view(character),
        "campaign_presets": get_campaign_presets_catalog(character),
        "field_abilities": get_available_field_abilities(character),
    }


def perform_haven_action(
    data: GameData,
    character: CharacterSheet,
    action: str,
    *,
    npc_id: str | None = None,
    item_id: str | None = None,
    inventory_index: int | None = None,
    contract_id: str | None = None,
    tier: str = "random",
    companion_name: str | None = None,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Execute a Haven Outpost interaction (NPCs, rumors, contracts, clinic, market, curiosities, companions)."""
    act = (action or "").strip().lower()
    valid_actions = {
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
    }
    if act not in valid_actions:
        raise ValueError(f"Unsupported Haven Outpost action {action!r}.")

    generator = _resolve_rng(rng)
    working_char = character.model_copy(deep=True)
    explorer_name = working_char.name or "Explorer"
    expedition = (
        ensure_expedition_living_fields(copy.deepcopy(working_char.expedition_state))
        if isinstance(working_char.expedition_state, dict)
        else None
    )
    day = int(expedition.get("day", 1)) if expedition else 1
    watch = int(expedition.get("watch", 1)) if expedition else 1

    if expedition is not None and act != "dismiss_debrief":
        cur_hex = _find_hex(
            expedition, int(expedition.get("current_q", 0)), int(expedition.get("current_r", 0))
        )
        if not (cur_hex and cur_hex.get("poi") == "settlement"):
            raise ValueError(
                "Return to Haven Outpost (0, 0) on the sector map to use Outpost services."
            )

    domars_delta = 0
    xp_awarded = 0
    speaker = "Haven Outpost"
    dialogue = ""
    summary = ""
    revealed_hex: dict[str, Any] | None = None
    unlocked_lore: dict[str, Any] | None = None
    extra_result: dict[str, Any] = {}
    record_journal = True

    if act == "talk_npc":
        npc = resolve_haven_npc(npc_id)
        speaker = str(npc["name"])
        dialogue = build_npc_contextual_greeting(
            npc, working_char, expedition=expedition, rng=generator
        )
        if npc["id"] == "shaman-orla":
            haven_state = (
                copy.deepcopy(working_char.haven_state)
                if isinstance(working_char.haven_state, dict)
                else {}
            )
            stats = working_char.campaign_stats if isinstance(working_char.campaign_stats, dict) else {}
            exp_done = int(stats.get("expeditions_completed", 0))
            orla_token = f"{exp_done}:{day}"
            if haven_state.get("orla_lore_token") != orla_token:
                slate, lore_xp, working_char = discover_lore_entry(working_char, rng=generator)
                haven_state["orla_lore_token"] = orla_token
                working_char = working_char.model_copy(update={"haven_state": haven_state})
                if slate:
                    unlocked_lore = slate
                    xp_awarded += lore_xp
                    dialogue += f" Listen closely — I remember an old chronicle: '{slate['title']}.'"
                    summary = f"Spoke with {speaker} and unlocked Lore Entry: {slate['title']} (+{lore_xp} XP)."
                else:
                    summary = f"Spoke with {speaker} beside the Haven hearth — every known chronicle is already archived."
            else:
                dialogue += (
                    " Walk another day past the palisade or chart a fresh sector, friend — "
                    "then sit by my fire again and I will stir another chronicle from the embers."
                )
                summary = f"Shared hearth wisdom with {speaker} at Haven Outpost."
        else:
            summary = f"Shared news with {speaker} ({npc['role']}) at Haven Outpost."
    elif act == "hear_rumor":
        if expedition is None:
            raise ValueError("Start an expedition before buying sector map rumors.")
        rumor_cost = int(get_active_campaign_modifiers(working_char)["rumor_cost_domars"])
        if working_char.domars < rumor_cost:
            raise ValueError(
                f"Caravan Master Tilda charges {rumor_cost} Domars for a sector rumor "
                f"(you have {working_char.domars})."
            )
        revealed_hex = _reveal_random_poi_hex(expedition, generator, prefer_vault=False)
        if revealed_hex is None:
            raise ValueError("Every major landmark in this sector is already marked on your chart!")
        if rumor_cost > 0:
            working_char = working_char.model_copy(
                update={"domars": working_char.domars - rumor_cost}
            )
        domars_delta = -rumor_cost
        direction = _hex_compass_direction(0, 0, int(revealed_hex["q"]), int(revealed_hex["r"]))
        dist = hex_distance(0, 0, int(revealed_hex["q"]), int(revealed_hex["r"]))
        lm = str(revealed_hex.get("landmark_name") or revealed_hex.get("poi_label") or "Ancient Site")
        speaker = "Caravan Master Tilda"
        dialogue = (
            f"Keep this quiet, {explorer_name} — my outriders spotted {lm} roughly {dist} hexes "
            f"{direction} of Haven at ({revealed_hex['q']}, {revealed_hex['r']}). I've pinned it on your map!"
        )
        cost_label = "Free (Watchtower Rank 3)" if rumor_cost == 0 else f"Paid {rumor_cost} Domars"
        summary = (
            f"{cost_label} for sector intel: revealed {lm} at "
            f"({revealed_hex['q']}, {revealed_hex['r']}) ({dist} hexes {direction})."
        )
        rumors = list(expedition.get("rumors_heard") or [])
        rumors.append(
            {
                "q": revealed_hex["q"],
                "r": revealed_hex["r"],
                "landmark": lm,
                "direction": direction,
                "distance": dist,
            }
        )
        expedition["rumors_heard"] = rumors
    elif act == "accept_contract":
        if expedition is None:
            raise ValueError("Start an expedition to accept Sector Contracts.")
        contracts = sync_sector_contract_progress(expedition)
        target = next((c for c in contracts if c.get("id") == contract_id), None)
        if target is None:
            raise ValueError(f"Contract {contract_id!r} not found in this sector.")
        target["accepted"] = True
        eff_domars = compute_effective_contract_domars(int(target["reward_domars"]), working_char)
        speaker = str(target.get("patron") or "Caravan Master Tilda")
        dialogue = f"Good hunting, {explorer_name}. Complete '{target['title']}' and come collect {eff_domars} domars!"
        summary = f"Accepted Sector Contract: {target['title']} (Reward: {eff_domars} Domars & {target['reward_xp']} XP)."
    elif act == "claim_contract":
        if expedition is None:
            raise ValueError("Start an expedition to claim Sector Contracts.")
        contracts = sync_sector_contract_progress(expedition)
        target = next((c for c in contracts if c.get("id") == contract_id), None)
        if target is None:
            raise ValueError(f"Contract {contract_id!r} not found in this sector.")
        if target.get("claimed"):
            raise ValueError("This Sector Contract has already been claimed.")
        if not target.get("completed"):
            raise ValueError("Contract objectives are not completed yet.")
        target["accepted"] = True
        target["claimed"] = True
        base_domars = int(target.get("reward_domars", 50))
        reward_domars = compute_effective_contract_domars(base_domars, working_char)
        claim_xp_mult = float(get_active_campaign_modifiers(working_char)["xp_mult"])
        reward_xp = round(int(target.get("reward_xp", 100)) * claim_xp_mult)
        working_char = working_char.model_copy(
            update={"domars": min(MAX_CURRENCY_VALUE, working_char.domars + reward_domars)}
        )
        working_char = _bump_campaign_stat(working_char, "domars_earned", reward_domars)
        xp_res, working_char = award_experience(
            working_char, reward_xp, reason=f"Completed contract: {target['title']}"
        )
        domars_delta = reward_domars
        xp_awarded = int(xp_res["xp_awarded"])
        speaker = str(target.get("patron") or "Caravan Master Tilda")
        dialogue = f"By the Ancients, you pulled it off! Here's your {reward_domars} domars, {explorer_name} — finest scout on the frontier!"
        summary = f"Completed Contract '{target['title']}': +{reward_domars} Domars & +{xp_awarded} XP!"
    elif act == "buy_supply":
        supply = next((s for s in HAVEN_SUPPLIES if s["id"] == (item_id or "")), None)
        if supply is None:
            raise ValueError(f"Supply item {item_id!r} is not stocked at Haven Outpost.")
        cost = compute_effective_supply_cost(
            int(supply["cost_domars"]), str(supply["id"]), working_char
        )
        if working_char.domars < cost:
            raise ValueError(
                f"Need {cost} Domars to buy {supply['name']} (you have {working_char.domars})."
            )
        updated_inv, _ = _stack_inventory_item(
            working_char.inventory,
            str(supply["name"]),
            notes=str(supply["notes"]),
            quantity=1,
        )
        working_char = working_char.model_copy(
            update={"inventory": updated_inv, "domars": working_char.domars - cost}
        )
        domars_delta = -cost
        speaker = "Doc Vex & Cog"
        dialogue = f"Freshly sealed {supply['name']} — keep it dry and within arm's reach out past the palisade!"
        summary = f"Purchased 1x {supply['name']} for {cost} Domars (Remaining: {working_char.domars} Domars)."
    elif act == "sell_curiosity":
        if inventory_index is None or inventory_index < 0 or inventory_index >= len(working_char.inventory):
            raise ValueError("Invalid inventory slot for curiosity sale.")
        inv_item = working_char.inventory[inventory_index]
        appraised = appraise_curiosity_item(inv_item.name, inv_item.notes)
        if appraised is None:
            raise ValueError("Old Rustjaw only buys weird pre-Collapse salvage curiosities.")
        payout = compute_effective_curiosity_offer(int(appraised["offer_domars"]), working_char)
        new_inv = [it.model_copy() for it in working_char.inventory]
        if inv_item.quantity > 1:
            new_inv[inventory_index] = inv_item.model_copy(update={"quantity": inv_item.quantity - 1})
        else:
            new_inv.pop(inventory_index)
        working_char = working_char.model_copy(
            update={
                "inventory": new_inv,
                "domars": min(MAX_CURRENCY_VALUE, working_char.domars + payout),
            }
        )
        working_char = _bump_campaign_stat(working_char, "curiosities_sold", 1)
        working_char = _bump_campaign_stat(working_char, "domars_earned", payout)
        domars_delta = payout
        slate, lore_xp, working_char = discover_lore_entry(
            working_char, lore_id="slate-curiosity-value", rng=generator
        )
        if slate:
            unlocked_lore = slate
            xp_awarded += lore_xp
        speaker = "Old Rustjaw"
        dialogue = str(appraised["appraisal_quote"])
        summary = f"Sold '{inv_item.name}' to Old Rustjaw for +{payout} Domars (Total: {working_char.domars})."
    elif act == "sell_all_curiosities":
        kept_inv: list[InventoryItem] = []
        items_sold: list[dict[str, Any]] = []
        total_domars = 0
        total_qty = 0
        for item in working_char.inventory:
            if item.quantity <= 0:
                continue
            appraised = appraise_curiosity_item(item.name, item.notes)
            if appraised is not None:
                unit_offer = compute_effective_curiosity_offer(
                    int(appraised["offer_domars"]), working_char
                )
                subtotal = unit_offer * int(item.quantity)
                total_domars += subtotal
                total_qty += int(item.quantity)
                items_sold.append(
                    {
                        "name": item.name,
                        "quantity": int(item.quantity),
                        "unit_domars": unit_offer,
                        "subtotal_domars": subtotal,
                    }
                )
            else:
                kept_inv.append(item.model_copy())
        if not items_sold:
            raise ValueError("No pre-Collapse curiosities in your pack for Old Rustjaw to appraise.")
        working_char = working_char.model_copy(
            update={
                "inventory": kept_inv,
                "domars": min(MAX_CURRENCY_VALUE, working_char.domars + total_domars),
            }
        )
        working_char = _bump_campaign_stat(working_char, "curiosities_sold", total_qty)
        working_char = _bump_campaign_stat(working_char, "domars_earned", total_domars)
        domars_delta = total_domars
        slate, lore_xp, working_char = discover_lore_entry(
            working_char, lore_id="slate-curiosity-value", rng=generator
        )
        if slate:
            unlocked_lore = slate
            xp_awarded += lore_xp
        speaker = "Old Rustjaw"
        dialogue = (
            f"Sweet Ancients' chrome, {explorer_name} — what a haul! "
            f"I'll take all {total_qty} pre-Collapse oddities off your hands for {total_domars} gleaming domars!"
        )
        summary = (
            f"Sold {total_qty} curiosity item(s) to Old Rustjaw for +{total_domars} Domars "
            f"(Total: {working_char.domars})."
        )
        extra_result["items_sold"] = items_sold
        extra_result["total_domars"] = total_domars
    elif act == "repair_companion":
        active_comp = get_active_companion_robot(working_char)
        if active_comp is not None:
            c_max_hp = int(active_comp["max_hp"])
            c_cur_hp = int(active_comp["current_hp"])
            c_scr_max = int(active_comp["energy_screen_max_hp"])
            c_scr_cur = int(active_comp["energy_screen_hp"])
            miss_hp = max(0, c_max_hp - c_cur_hp)
            miss_scr = max(0, c_scr_max - c_scr_cur)
            base_cost = max(5, miss_hp * 2 + miss_scr) if (miss_hp > 0 or miss_scr > 0) else 0
            eff_cost = compute_effective_robot_repair_cost(base_cost, working_char)
        else:
            base_cost = 0
            eff_cost = 0
        if active_comp is not None and base_cost > 0 and eff_cost != base_cost:
            if working_char.domars < eff_cost:
                raise ValueError(
                    f"Insufficient Domars for field repair (requires {eff_cost} Domars, explorer has {working_char.domars})."
                )
            repaired = copy.deepcopy(active_comp)
            repaired["current_hp"] = c_max_hp
            repaired["hit_points"] = c_max_hp
            repaired["energy_screen_hp"] = c_scr_max
            repaired["status"] = "active"
            target_slug = str(repaired.get("slug") or repaired.get("id") or "")
            updated_companions = [
                repaired
                if isinstance(entry, dict)
                and (entry.get("slug") == target_slug or entry.get("id") == target_slug)
                else copy.deepcopy(entry)
                for entry in working_char.companions
            ]
            working_char = working_char.model_copy(
                update={
                    "domars": working_char.domars - eff_cost,
                    "companions": updated_companions,
                }
            )
            rep_res = {
                "repaired_hp": miss_hp,
                "repaired_screen": miss_scr,
                "cost_domars": eff_cost,
                "companion": repaired,
            }
        else:
            rep_res, working_char = repair_companion_on_character(working_char, data)
        domars_delta = -int(rep_res["cost_domars"])
        comp_name = str(rep_res["companion"].get("name") or "Companion Robot")
        speaker = "Doc Vex & Cog"
        dialogue = f"Fresh welds and charged screen capacitors! {comp_name} is purring like 2318 again!"
        summary = (
            f"Field-repaired {comp_name} (+{rep_res['repaired_hp']} HP, +{rep_res['repaired_screen']} Screen) "
            f"for {rep_res['cost_domars']} Domars."
        )
    elif act == "rest_heal":
        rest_mods = get_active_campaign_modifiers(working_char)
        rest_fee = 10 if bool(rest_mods.get("harsh_wastes")) else 0
        if rest_fee > 0:
            if int(working_char.domars) < rest_fee:
                raise ValueError(
                    f"Harsh Wastes active: Haven rest costs {rest_fee} Domars "
                    f"(you have {working_char.domars})."
                )
            working_char = working_char.model_copy(
                update={"domars": int(working_char.domars) - rest_fee}
            )
            domars_delta = -rest_fee
        fee_note = f" (Harsh Wastes fee: {rest_fee} Domars)" if rest_fee > 0 else ""
        old_hp = int(working_char.current_hp)
        max_hp = int(working_char.max_hp)
        cleaned_hazards = [
            h
            for h in working_char.active_hazards
            if isinstance(h, dict)
            and not bool(h.get("fatal"))
            and not bool(h.get("lethal_expired"))
            and str(h.get("note") or "").strip().lower() != "radiation_fatal"
        ]
        stabilized = len(cleaned_hazards) < len(working_char.active_hazards) or old_hp <= 0
        screen_recharged = False
        screen_note = ""
        if rest_mods["free_screen_recharge_on_rest"]:
            active_comp = get_active_companion_robot(working_char)
            if active_comp is not None:
                scr_max = int(active_comp.get("energy_screen_max_hp") or 0)
                scr_cur = int(active_comp.get("energy_screen_hp") or 0)
                if scr_max > 0 and scr_cur < scr_max:
                    target_slug = str(active_comp.get("slug") or active_comp.get("id") or "")
                    recharged = copy.deepcopy(active_comp)
                    recharged["energy_screen_hp"] = scr_max
                    updated_companions = [
                        recharged
                        if isinstance(entry, dict)
                        and (entry.get("slug") == target_slug or entry.get("id") == target_slug)
                        else copy.deepcopy(entry)
                        for entry in working_char.companions
                    ]
                    working_char = working_char.model_copy(update={"companions": updated_companions})
                    screen_recharged = True
                    screen_note = (
                        f" Robot Bay Rank 2+ recharged {active_comp.get('name', 'Companion')}'s "
                        f"Energy Screen ({scr_cur} -> {scr_max}) for free."
                    )
        if expedition is None:
            new_hp = max_hp
            healed_hp = max(0, new_hp - old_hp)
            working_char = working_char.model_copy(
                update={"current_hp": new_hp, "active_hazards": cleaned_hazards}
            )
            speaker = "Doc Vex & Cog"
            dialogue = (
                f"Hot broth, clean dressings, and a quiet bunk by the hearth, {explorer_name}. "
                "You're patched back to full fighting trim!"
            )
            stab_note = " Stabilized critical trauma." if stabilized else ""
            summary = f"Full Haven clinic recovery{fee_note}: restored {healed_hp} HP ({new_hp}/{max_hp} HP).{stab_note}{screen_note}"
        else:
            heal_roll = roll_dice(2, 6, rng=generator)
            new_hp = min(max_hp, max(1, old_hp + heal_roll))
            healed_hp = max(0, new_hp - old_hp)
            working_char = working_char.model_copy(
                update={"current_hp": new_hp, "active_hazards": cleaned_hazards}
            )
            speaker = "Doc Vex & Cog"
            dialogue = (
                f"Hold still while Cog tapes that splint, {explorer_name} — good clean rest inside "
                f"the stockade beats sleeping in radioactive scrub! (+{healed_hp} HP)"
            )
            summary = (
                f"Rested at Haven Clinic (2d6={heal_roll}){fee_note}: restored {healed_hp} HP "
                f"({new_hp}/{max_hp} HP).{screen_note}"
            )
        extra_result["healed_hp"] = healed_hp
        extra_result["stabilized"] = stabilized
        extra_result["companion_screen_recharged"] = screen_recharged
        extra_result["rest_cost_domars"] = rest_fee
    elif act == "recruit_companion":
        if get_active_companion_robot(working_char) is not None:
            raise ValueError(
                "You already have an active Companion Robot assigned! "
                "Repair it at Doc Vex's bay or release it in the Workshop before recruiting another."
            )
        rolled = roll_companion_robot(
            data,
            character=working_char,
            tier=tier,
            name=companion_name,
            rng=generator,
        )
        assigned, working_char = assign_robot_to_character(working_char, rolled)
        comp_name = str(assigned.get("name") or "Companion Robot")
        comp_class = str(assigned.get("chassis_type") or assigned.get("classification") or "Robotic Unit")
        speaker = "Doc Vex & Cog"
        dialogue = (
            f"Cog just cleared the logic diagnostics on {comp_name} ({comp_class}) — "
            f"servos greased, Stage {assigned.get('security_stage', 1)} transponder synced to your voiceprint!"
        )
        summary = (
            f"Recruited Companion Robot {comp_name} ({comp_class}, "
            f"{assigned.get('max_hp')} HP, AC {assigned.get('armor_class')})."
        )
        extra_result["companion"] = assigned
    elif act == "dismiss_debrief":
        haven_state = (
            copy.deepcopy(working_char.haven_state)
            if isinstance(working_char.haven_state, dict)
            else {}
        )
        if isinstance(haven_state.get("last_debrief"), dict):
            haven_state["last_debrief"]["acknowledged"] = True
            working_char = working_char.model_copy(update={"haven_state": haven_state})
        speaker = "Haven Outpost"
        dialogue = "Debrief archived in Haven's ledger — ready for your next frontier contract."
        summary = "Acknowledged expedition debrief."
        record_journal = False
    elif act == "use_curiosity":
        if inventory_index is None:
            raise ValueError("Specify inventory_index to activate a curiosity item.")
        use_res, working_char = resolve_curiosity_interaction(
            working_char,
            int(inventory_index),
            rng=generator,
        )
        xp_awarded = int(use_res.get("xp_awarded") or 0)
        speaker = "Old Rustjaw"
        dialogue = str(use_res["dialogue"])
        summary = str(use_res["summary"])
        extra_result["curiosity_effect"] = use_res

    working_char = refresh_explorer_titles(working_char)
    updated_journal = working_char.campaign_journal
    if record_journal:
        updated_journal = append_journal_entry(
            working_char,
            day=day,
            watch=watch,
            hex_coord="(0, 0)",
            terrain="clear",
            event_type="settlement",
            title=f"Haven Outpost · {speaker}",
            flavor=dialogue,
            mechanics=summary,
        )
    updated_character = refresh_explorer_titles(
        working_char.model_copy(
            deep=True,
            update={
                "expedition_state": expedition,
                "campaign_journal": updated_journal,
            },
        )
    )
    return (
        {
            "action": act,
            "speaker": speaker,
            "dialogue": dialogue,
            "summary": summary,
            "domars_delta": domars_delta,
            "xp_awarded": xp_awarded,
            "revealed_hex": revealed_hex,
            "unlocked_lore": unlocked_lore,
            **extra_result,
            "expedition": expedition,
            "haven": get_haven_outpost_state(data, updated_character, rng=generator),
            "experience_status": get_experience_status(updated_character),
        },
        updated_character,
    )


def trigger_campfire_moment(
    data: GameData,
    character: CharacterSheet,
    *,
    mode: str = "reflect",
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Trigger an atmospheric campfire reflection or star-chart Vault compass check."""
    del data
    if not isinstance(character.expedition_state, dict):
        raise ValueError("Start an expedition to use Campfire Reflections or Star-Chart Bearings.")
    if is_explorer_in_stasis(character):
        raise ValueError(
            "Explorer is suspended in a Stasis Chamber. Exit stasis at the medical bay first."
        )
    if is_explorer_fallen(character):
        raise ValueError(
            "Explorer is fallen (0 HP or fatal affliction). Stabilize or evacuate to Haven first."
        )
    generator = _resolve_rng(rng)
    expedition = ensure_expedition_living_fields(copy.deepcopy(character.expedition_state))
    if is_vault_delve_active(expedition):
        raise ValueError(
            "You are inside an Ancient Vault delve. Complete the room, extract safely, or resolve the active encounter first."
        )
    cur_q = int(expedition.get("current_q", 0))
    cur_r = int(expedition.get("current_r", 0))
    cur_hex = _find_hex(expedition, cur_q, cur_r) or {}
    terrain = str(cur_hex.get("terrain") or "clear")
    sector = str(expedition.get("sector_name") or "the Gamma Sector")
    day = int(expedition.get("day", 1))
    watch = int(expedition.get("watch", 1))

    working_char = character.model_copy(deep=True)
    clean_mode = (mode or "reflect").strip().lower()
    if clean_mode == "star_chart":
        vault = next((h for h in expedition.get("hexes", []) if h.get("poi") == "vault_objective"), None)
        if vault is None:
            bearing_text = "The shattered stars wheel overhead, revealing no sealed Vault signal in this sector."
            compass_meta = None
        else:
            dist = hex_distance(cur_q, cur_r, int(vault["q"]), int(vault["r"]))
            direction = _hex_compass_direction(cur_q, cur_r, int(vault["q"]), int(vault["r"]))
            if dist == 0:
                bearing_text = "You stand directly at the threshold of the Ancient Vault Spire!"
            else:
                bearing_text = (
                    f"Ancient relay static ticks steadily toward the {direction}: the Sector Vault Spire "
                    f"lies approximately {dist} hex(es) {direction} of your current camp."
                )
            compass_meta = {
                "direction": direction,
                "distance": dist,
                "objective_completed": bool(expedition.get("objective_completed")),
            }
        banter = generate_companion_banter(working_char, "camp", terrain=terrain, rng=generator)
        return (
            {
                "mode": "star_chart",
                "title": f"Wasteland Star-Chart · {sector}",
                "scene_image": CAMPFIRE_SCENE_IMAGE,
                "reflection": bearing_text,
                "compass": compass_meta,
                "companion_banter": banter,
                "expedition": expedition,
            },
            working_char,
        )

    moment = generate_campfire_reflection(working_char, sector, terrain, rng=generator)
    updated_journal = append_journal_entry(
        working_char,
        day=day,
        watch=watch,
        hex_coord=format_hex_coord(cur_q, cur_r),
        terrain=terrain,
        event_type="camp",
        title=moment["title"],
        flavor=moment["reflection"],
        mechanics="Campfire reflection logged to Campaign Journal.",
    )
    updated_char = working_char.model_copy(deep=True, update={"campaign_journal": updated_journal})
    return (
        {
            "mode": "reflect",
            "scene_image": CAMPFIRE_SCENE_IMAGE,
            **moment,
            "expedition": expedition,
        },
        updated_char,
    )
