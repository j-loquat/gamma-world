"""Gamma World 1st Edition Combat Arena engine."""

from __future__ import annotations

import random
import re
import time
import uuid
from typing import Any

from app.engine.artifacts import parse_condition_from_notes, roll_salvage
from app.engine.characters import (
    CharacterSheet,
    EquippedArmor,
    EquippedWeapon,
    has_total_carapace,
)
from app.engine.combat_catalog import (
    compute_character_combat_modifiers,
    get_artifact_combat_rule,
    get_common_gear_combat_rule,
    get_equipped_armor_energy_absorption,
    get_mental_mutation_rule,
    get_physical_mutation_rule,
)
from app.engine.combat_flavor import (
    classify_weapon_kind,
    narrate_combat_start,
    narrate_companion_attack,
    narrate_companion_damaged,
    narrate_companion_immunity,
    narrate_companion_medical_patch,
    narrate_companion_start,
    narrate_condition_event,
    narrate_inventory_use,
    narrate_monster_attack,
    narrate_monster_morale,
    narrate_paralysis_recovery,
    narrate_physical_mutation_power,
    narrate_player_mental_attack,
    narrate_player_rest_turn,
    narrate_player_weapon_attack,
)
from app.engine.combat_tactics import (
    build_tactical_arena_context,
    compute_monster_range_modifiers,
    compute_weapon_range_modifiers,
)
from app.engine.creatures import get_creature, roll_creature_encounter
from app.engine.data_store import GameData
from app.engine.dice import parse_and_roll, roll_dice, roll_individual
from app.engine.equipment import (
    equip_inventory_item_on_character,
    get_outfitter_catalog,
    heal_character,
)
from app.engine.inventory_state import (
    parse_shots_from_notes,
    resolve_inventory_target,
)
from app.engine.logistics import (
    compute_companion_bond_info,
    is_ammo_clip_item,
    is_energy_cell_item,
)
from app.engine.matrices import (
    resolve_mental_attack,
    resolve_physical_attack_m1,
    resolve_physical_attack_m2,
    resolve_poison,
    resolve_radiation,
)
from app.engine.workshop import (
    evaluate_robot_clearance,
    get_active_companion_robot,
    normalize_companion_robot,
)

_LEADING_INT_RE = re.compile(r"^\s*(\d+)")
_FIXED_HP_RE = re.compile(r"^\s*(\d+)\s*(?:hit\s*points?|hp)\b", re.IGNORECASE)
_DAMAGE_DICE_EXPLICIT_RE = re.compile(
    r"\b(\d+d\d+(?:\s*[+-]\s*\d+)?)\s*(?:points?\s+of\s+)?(?:damage|hp|hit\s*points?)\b",
    re.IGNORECASE,
)
_DICE_PAREN_DAMAGE_RE = re.compile(
    r"\b\d+\s+dice\s*\((\d+d\d+)\)\s*(?:of\s+)?damage\b",
    re.IGNORECASE,
)
_GENERIC_DICE_RE = re.compile(r"\b(\d+d\d+(?:\s*[+-]\s*\d+)?)\b", re.IGNORECASE)
_MS_RE = re.compile(
    r"(?:mental\s+strength(?:\s+of)?\s+(\d+)(?!\s*[-–]\s*\d+))"
    r"|(?:\b(\d+)\s+mental\s+strength\b)"
    r"|(?:\bms\s+(\d+)\b)",
    re.IGNORECASE,
)

_POISON_INTENSITY_RE = re.compile(
    r"(?:(?:poison|venom|toxic)\s*(?:attack|claws?|spines?|scales?|bite|sting|spit|gas|darts?|spores?)?\b[^.]{0,45}?\bintensity\s+(\d+))"
    r"|(?:\bintensity\s+(\d+)\s+(?:paralytic\s+)?(?:contact\s+)?(?:poison|venom|toxin)\b)",
    re.IGNORECASE,
)
_POISON_RANDOM_RE = re.compile(
    r"(?:poison|venom)\s+(?:attack|claws?|spines?|scales?|bite|sting|spit|gas|spores?)[^.]{0,40}random\s+intensity"
    r"|(?:poisonous|venomous|toxic)\s+(?:bite|claws?|spines?|spit|sting|spores?|gas|fangs?|scales?)"
    r"|\bcontact\s+poison\b",
    re.IGNORECASE,
)
_POISON_PARALYTIC_RE = re.compile(
    r"\bparalytic(?:\s+contact)?\s+poison\b|\b(?:poison|venom)[^.]{0,35}\bparaly",
    re.IGNORECASE,
)
_RADIATION_INTENSITY_RE = re.compile(
    r"(?:(?:radiation|radioactive)\s*(?:attack|beam|blast|burst|emission|pulse|ray|eyes?|aura|oil)?\b[^.]{0,45}?\bintensity\s+(\d+))"
    r"|(?:\bintensity\s+(\d+)\s+(?:radiation|radioactive)\b)",
    re.IGNORECASE,
)
_RADIATION_RANDOM_RE = re.compile(
    r"radiation[^.]{0,40}random\s+intensity"
    r"|emits?\s+[^.]{0,30}radiation"
    r"|\bradiated\s+eyes?\b"
    r"|\bradiation\s+(?:eyes?|aura|beam|blast|burst|ray)\b"
    r"|\bradioactive\s+(?:aura|beam|blast|burst|eyes?)\b",
    re.IGNORECASE,
)
_DX_EXPLICIT_RE = re.compile(
    r"(?:\bdexterity(?:\s+of|\s+is|\s*:)?\s+(\d+)\b)"
    r"|(?:\b(\d+)\s+dexterity\b)"
    r"|(?:\bdx(?:\s+of|\s+is|\s*:)?\s+(\d+)\b)"
    r"|(?:\b(\d+)\s+in\s+all\s+(?:categories|attributes)\b)",
    re.IGNORECASE,
)
_ENERGY_SCREEN_HP_RE = re.compile(
    r"(?:energy\s+screen[^0-9]{0,25}(\d+)\s*(?:hp|hit\s*points?)?)"
    r"|(?:\b(\d+)\s*(?:hp|hit\s*points?)\s*energy\s+screen\b)",
    re.IGNORECASE,
)
_FEARLESS_PHRASES: tuple[str, ...] = (
    "fight to the death",
    "fights to the death",
    "fighting to the death",
    "never retreat",
    "never retreats",
    "no morale",
    "morale: none",
    "immune to morale",
    "fearless",
)

_DEFECT_MENTAL_KEYWORDS: tuple[str, ...] = (
    "multiple damage",
    "hostility field",
    "anti-reflection",
    "complete mental block",
    "epilepsy",
    "fear impulse",
    "mental defenselessness",
    "poor dual brain",
)

_PAREN_STRIP_RE = re.compile(r"\([^)]*\)")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")

_EXPLICIT_ITEM_ALIASES: dict[str, str] = {
    "frag grenade": "fragmentation-grenade",
    "fragmentation grenade": "fragmentation-grenade",
    "chem grenade": "chemical-explosive-grenade",
    "chemical grenade": "chemical-explosive-grenade",
    "gas grenade": "tear-gas-grenade",
    "longsword": "long-sword",
    "shortsword": "short-sword",
    "greatsword": "two-handed-sword",
    "two handed sword": "two-handed-sword",
    "2h sword": "two-handed-sword",
    "battleaxe": "battle-axe",
    "handaxe": "hand-axe",
    "hatchet": "hand-axe",
    "morningstar": "morning-star",
    "polearm": "pole-arms",
    "pole arm": "pole-arms",
    "pole arms": "pole-arms",
    "halberd": "pole-arms",
    "glaive": "pole-arms",
    "bow": "bow",
    "longbow": "bow",
    "shortbow": "bow",
    "crossbow": "crossbow",
    "furs": "furs-or-skins",
    "skins": "furs-or-skins",
    "furs or skins": "furs-or-skins",
    "hide armor": "cured-hide-armor",
    "cured hide": "cured-hide-armor",
    "cured hide armor": "cured-hide-armor",
    "plant fiber armor": "cured-hide-armor",
    "sheath metal armor": "sheath-metal-armor",
    "piece metal armor": "sheath-metal-armor",
    "metal armor": "sheath-metal-armor",
    "vibroblade": "vibro-blade",
    "vibrodagger": "vibro-dagger",
    "blaster": "mark-v-blaster",
    "blaster rifle": "mark-vii-blaster-rifle",
    "black ray": "black-ray-gun",
}

_THROWABLE_CATEGORIES: frozenset[str] = frozenset({"grenades", "bombs_and_missiles"})


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


def _parse_leading_int(text: Any, default: int) -> int:
    match = _LEADING_INT_RE.match(str(text or ""))
    return int(match.group(1)) if match else default


def _parse_creature_hd(hd_expr: Any) -> int:
    raw = str(hd_expr or "").strip()
    fixed = _FIXED_HP_RE.match(raw)
    if fixed:
        # Androids use fixed HP (40, 50, 75); map to Matrix II HD bracket (8, 10, 15).
        return max(1, int(fixed.group(1)) // 5)
    return max(1, _parse_leading_int(raw, 1))


def _infer_fallback_flavor_kind(full_text: str) -> str:
    lowered = full_text.lower()
    if "laser" in lowered:
        return "laser"
    if any(
        tok in lowered
        for tok in (
            "radiated eyes",
            "radiation eyes",
            "radiation aura",
            "radioactive aura",
            "radiation blast",
            "radiation beam",
            "radiation burst",
            "emits radiation",
        )
    ) or ("radiation" in lowered and "emits" in lowered):
        return "radiation"
    if any(
        tok in lowered
        for tok in ("mental blast", "psychic blast", "psionic", "life leech", "death field", "cryokinesis", "pyrokinesis")
    ):
        return "psychic"
    if any(
        tok in lowered
        for tok in (
            "electrical",
            "electricity",
            "lightning",
            "electric shock",
            "heat beam",
            "heat generation",
            "heat wave",
            "thermal",
            "fire breath",
            "flame",
            "sonic",
            "blaster",
            "plasma",
        )
    ):
        return "energy"
    if "acid" in lowered or "dissolving" in lowered:
        return "acid"
    if "spore" in lowered or "gas cloud" in lowered:
        return "spore"
    if "tentacle" in lowered or "vine" in lowered or "tendril" in lowered:
        return "tentacle"
    if "spit" in lowered:
        return "spit"
    if "sting" in lowered or "proboscis" in lowered or "spine" in lowered or "quill" in lowered:
        return "sting"
    if "claw" in lowered or "talon" in lowered:
        return "claw"
    if "bite" in lowered or "fang" in lowered or "jaw" in lowered or "mandible" in lowered:
        return "bite"
    return "generic"


def _dx_initiative_modifier(dx_score: int) -> int:
    """Return canonical 1978 Gamma World 1E Dexterity modifier (DX > 15: +1/pt; DX < 6: -1/pt)."""
    if dx_score > 15:
        return dx_score - 15
    if dx_score < 6:
        return -(6 - dx_score)
    return 0


def _parse_creature_dexterity(creature: dict[str, Any]) -> int:
    """Extract explicit creature Dexterity from combat_profile, stats, description, or special_abilities."""
    raw_cp = creature.get("combat_profile")
    if isinstance(raw_cp, dict) and raw_cp.get("dexterity") is not None:
        try:
            return _clamp(int(raw_cp["dexterity"]), 3, 18)
        except (TypeError, ValueError):
            pass

    stats = creature.get("stats")
    if isinstance(stats, dict) and stats.get("dexterity") is not None:
        try:
            return _clamp(int(stats["dexterity"]), 3, 18)
        except (TypeError, ValueError):
            pass

    if creature.get("dexterity") is not None:
        try:
            return _clamp(int(creature["dexterity"]), 3, 18)
        except (TypeError, ValueError):
            pass

    chunks: list[str] = [str(creature.get("description") or "")]
    for ability in creature.get("special_abilities", []):
        if isinstance(ability, dict):
            chunks.append(f"{ability.get('name', '')}: {ability.get('description', '')}")
        else:
            chunks.append(str(ability))
    if isinstance(raw_cp, dict):
        if raw_cp.get("special_tactics"):
            chunks.append(str(raw_cp["special_tactics"]))
        for atk in raw_cp.get("attacks") or []:
            if isinstance(atk, dict) and atk.get("special_note"):
                chunks.append(str(atk["special_note"]))

    combined = " ".join(chunks)
    match = _DX_EXPLICIT_RE.search(combined)
    if match:
        raw_val = match.group(1) or match.group(2) or match.group(3) or match.group(4)
        if raw_val:
            return _clamp(int(raw_val), 3, 18)
    return 10


def _is_fearless_creature(creature: dict[str, Any], profile: dict[str, Any]) -> bool:
    """Return True if the creature never fails morale (morale >= 12, Android/robot/construct, or fearless)."""
    morale_val = profile.get("morale")
    if morale_val is not None:
        try:
            if int(morale_val) >= 12:
                return True
        except (TypeError, ValueError):
            pass

    raw_cp = creature.get("combat_profile")
    if isinstance(raw_cp, dict) and raw_cp.get("morale") is not None:
        try:
            if int(raw_cp["morale"]) >= 12:
                return True
        except (TypeError, ValueError):
            pass

    is_robot = (
        creature.get("workshop_kind") == "robot"
        or creature.get("security_stage") is not None
        or bool(creature.get("is_robot"))
    )
    if is_robot:
        return True

    identity_text = " ".join(
        [
            str(creature.get("slug") or ""),
            str(creature.get("name") or ""),
            str(creature.get("base_species") or ""),
        ]
    ).lower()
    if any(tok in identity_text for tok in ("android", "robot", "construct", "automaton")):
        return True

    chunks: list[str] = [str(creature.get("description") or "")]
    for ability in creature.get("special_abilities", []):
        if isinstance(ability, dict):
            chunks.append(f"{ability.get('name', '')}: {ability.get('description', '')}")
        else:
            chunks.append(str(ability))
    if isinstance(raw_cp, dict) and raw_cp.get("special_tactics"):
        chunks.append(str(raw_cp["special_tactics"]))
    combined = " ".join(chunks).lower()
    return any(phrase in combined for phrase in _FEARLESS_PHRASES)


def _parse_creature_energy_screen_hp(creature: dict[str, Any]) -> int:
    """Extract enemy Energy Screen HP from robot/creature fields, combat_profile, armor, or features."""
    raw_cp = creature.get("combat_profile") if isinstance(creature.get("combat_profile"), dict) else {}
    raw_stats = creature.get("stats") if isinstance(creature.get("stats"), dict) else {}
    source_data = creature.get("source_data") if isinstance(creature.get("source_data"), dict) else {}
    source_stats = source_data.get("stats") if isinstance(source_data.get("stats"), dict) else {}

    for candidate in (
        creature.get("energy_screen_hp"),
        creature.get("energy_screen_max_hp"),
        raw_cp.get("energy_screen_hp"),
        raw_cp.get("energy_screen_max_hp"),
        raw_stats.get("energy_screen_hp"),
        source_data.get("energy_screen_hp"),
        source_stats.get("energy_screen_hp"),
    ):
        if candidate is not None:
            try:
                val = int(candidate)
                if val > 0:
                    return val
            except (TypeError, ValueError):
                pass

    text_chunks: list[str] = []
    for key in ("armor", "construction", "description"):
        if creature.get(key):
            text_chunks.append(str(creature[key]))
    for item in raw_cp.get("resistances") or []:
        text_chunks.append(str(item))
    for ability in creature.get("special_abilities") or []:
        if isinstance(ability, dict):
            text_chunks.append(f"{ability.get('name', '')}: {ability.get('description', '')}")
        else:
            text_chunks.append(str(ability))

    features = creature.get("features") or source_data.get("features") or []
    if isinstance(features, (list, tuple, set)):
        for feat in features:
            text_chunks.append(str(feat))
    elif features:
        text_chunks.append(str(features))

    combined = " ".join(text_chunks)
    match = _ENERGY_SCREEN_HP_RE.search(combined)
    if match:
        raw_val = match.group(1) or match.group(2)
        if raw_val:
            return max(0, int(raw_val))

    lowered = combined.lower()
    if "energy screen" in lowered or "energy_screen" in lowered:
        return 50
    return 0


def _apply_energy_screen(
    damage: int,
    target_hp: int,
    screen_hp: int,
    *,
    instant_kill: bool = False,
) -> tuple[int, int, int, bool]:
    """Absorb incoming damage through an enemy's Energy Screen before touching chassis HP.

    Returns (screen_absorbed, new_screen_hp, new_target_hp, target_defeated).
    """
    safe_screen = max(0, int(screen_hp or 0))
    safe_damage = max(0, int(damage or 0))
    if instant_kill:
        if safe_screen > 0:
            if safe_damage > 0:
                absorbed = min(safe_screen, safe_damage)
                new_screen = safe_screen - absorbed
                hull_dmg = safe_damage - absorbed
                new_hp = max(0, target_hp - hull_dmg)
                return absorbed, new_screen, new_hp, new_hp <= 0
            return 0, safe_screen, target_hp, target_hp <= 0
        return 0, 0, 0, True

    absorbed = min(safe_screen, safe_damage)
    new_screen = safe_screen - absorbed
    hull_dmg = safe_damage - absorbed
    new_hp = max(0, target_hp - hull_dmg)
    return absorbed, new_screen, new_hp, new_hp <= 0


def _normalize_structured_attack(raw: dict[str, Any]) -> dict[str, Any]:
    p_int = raw.get("poison_intensity")
    r_int = raw.get("radiation_intensity")
    m_ms = raw.get("mental_attack_ms")
    return {
        "name": str(raw.get("name") or "Attack").strip(),
        "count": max(1, int(raw.get("count", 1) or 1)),
        "damage_dice": str(raw.get("damage_dice") if raw.get("damage_dice") is not None else "1d6").strip() or "0",
        "attack_type": str(raw.get("attack_type") or "melee").strip().lower(),
        "flavor_kind": str(raw.get("flavor_kind") or "generic").strip().lower(),
        "poison_intensity": _clamp(int(p_int), 3, 18) if p_int is not None else None,
        "poison_random": bool(raw.get("poison_random", False)),
        "poison_paralytic": bool(raw.get("poison_paralytic", False)),
        "radiation_intensity": _clamp(int(r_int), 3, 18) if r_int is not None else None,
        "radiation_random": bool(raw.get("radiation_random", False)),
        "mental_attack_ms": _clamp(int(m_ms), 3, 18) if m_ms is not None else None,
        "special_note": str(raw["special_note"]).strip() if raw.get("special_note") else None,
    }


def _summarize_hazards_from_attacks(attacks: list[dict[str, Any]]) -> list[str]:
    hazards: list[str] = []
    seen: set[str] = set()
    for atk in attacks:
        poison_prefix = "Paralytic Poison" if atk["poison_paralytic"] else "Poison"
        if atk["poison_intensity"] is not None:
            tag = f"{poison_prefix} (Intensity {atk['poison_intensity']})"
            if tag not in seen:
                seen.add(tag)
                hazards.append(tag)
        elif atk["poison_random"]:
            tag = f"{poison_prefix} (Random Intensity 3d6)"
            if tag not in seen:
                seen.add(tag)
                hazards.append(tag)
        if atk["radiation_intensity"] is not None:
            tag = f"Radiation (Intensity {atk['radiation_intensity']})"
            if tag not in seen:
                seen.add(tag)
                hazards.append(tag)
        elif atk["radiation_random"]:
            tag = "Radiation (Random Intensity 3d6)"
            if tag not in seen:
                seen.add(tag)
                hazards.append(tag)
        if atk["attack_type"] == "mental" and atk["mental_attack_ms"] is not None:
            tag = f"Mental Attack (MS {atk['mental_attack_ms']})"
            if tag not in seen:
                seen.add(tag)
                hazards.append(tag)
    return hazards


def _format_attacks_summary(
    hit_dice: int,
    attack_mode: str,
    attacks: list[dict[str, Any]],
    hazards: list[str],
) -> str:
    parts: list[str] = []
    for atk in attacks:
        prefix = f"{atk['count']}x " if atk["count"] > 1 else ""
        dmg = atk["damage_dice"]
        if atk["attack_type"] == "mental":
            ms_txt = f"MS {atk['mental_attack_ms']}" if atk["mental_attack_ms"] else "Mental"
            detail = f"{ms_txt}, {dmg}" if dmg not in ("0", "") else ms_txt
        elif dmg in ("0", ""):
            detail = atk["attack_type"]
        else:
            detail = dmg
        parts.append(f"{prefix}{atk['name']} ({detail})")
    joiner = " / " if attack_mode == "choose" else ", "
    mode_prefix = "Choice: " if attack_mode == "choose" and len(parts) > 1 else ""
    routine = f"{mode_prefix}{joiner.join(parts)}" if parts else "1d6 damage"
    hazard_suffix = f" + {', '.join(hazards)}" if hazards else ""
    return f"HD {hit_dice} (Matrix II): {routine}{hazard_suffix}"


def _extract_dice_from_text(text: str, default: str | None = None) -> str | None:
    paren_match = _DICE_PAREN_DAMAGE_RE.search(text)
    if paren_match:
        return paren_match.group(1).replace(" ", "")
    explicit_match = _DAMAGE_DICE_EXPLICIT_RE.search(text)
    if explicit_match:
        return explicit_match.group(1).replace(" ", "")
    for match in _GENERIC_DICE_RE.finditer(text):
        start = max(0, match.start() - 25)
        context = text[start : match.start()].lower()
        if "intensity" in context:
            continue
        return match.group(1).replace(" ", "")
    return default


def _extract_poison_from_text(text: str) -> tuple[int | None, bool, bool]:
    lowered = text.lower()
    if any(
        tok in lowered
        for tok in ("poison resistance", "poison immunity", "immune to poison", "resistant to poison")
    ) and not any(
        tok in lowered
        for tok in ("poisonous", "venom", "poison bite", "poison claw", "poison spine", "poison spit", "poison spore", "contact poison", "poison attack", "poison gas")
    ):
        return None, False, False

    poison_intensity: int | None = None
    poison_random = False
    p_match = _POISON_INTENSITY_RE.search(text)
    if p_match:
        raw_p = p_match.group(1) or p_match.group(2)
        if raw_p:
            poison_intensity = _clamp(int(raw_p), 3, 18)
    elif _POISON_RANDOM_RE.search(text):
        poison_random = True
    poison_paralytic = bool(
        (poison_intensity is not None or poison_random)
        and _POISON_PARALYTIC_RE.search(text)
    )
    return poison_intensity, poison_random, poison_paralytic


def _extract_radiation_from_text(text: str) -> tuple[int | None, bool]:
    lowered = text.lower()
    if any(
        tok in lowered
        for tok in ("radiation resistance", "radiation immunity", "radiation detection", "radiation avoidance", "resistant bark")
    ) and not any(
        tok in lowered
        for tok in ("radiated eyes", "radiation eyes", "radiation aura", "radioactive aura", "radiation blast", "radiation beam", "radiation burst", "emits", "random intensity")
    ):
        return None, False

    radiation_intensity: int | None = None
    radiation_random = False
    r_match = _RADIATION_INTENSITY_RE.search(text)
    if r_match:
        raw_r = r_match.group(1) or r_match.group(2)
        if raw_r:
            radiation_intensity = _clamp(int(raw_r), 3, 18)
    elif _RADIATION_RANDOM_RE.search(text):
        radiation_random = True
    return radiation_intensity, radiation_random


def _synthesize_fallback_attacks(
    creature: dict[str, Any],
    full_text: str,
    default_damage_dice: str,
    mental_strength: int,
    poison_intensity: int | None,
    poison_random: bool,
    poison_paralytic: bool,
    radiation_intensity: int | None,
    radiation_random: bool,
) -> list[dict[str, Any]]:
    """Synthesize structured attacks from description and special_abilities when combat_profile lacks attacks."""
    attacks: list[dict[str, Any]] = []
    seen_names: set[str] = set()

    def _add(atk: dict[str, Any]) -> None:
        key = atk["name"].strip().lower()
        if key not in seen_names:
            seen_names.add(key)
            attacks.append(_normalize_structured_attack(atk))

    for ability in creature.get("special_abilities", []):
        if not isinstance(ability, dict):
            continue
        ab_name = str(ability.get("name") or "").strip()
        ab_desc = str(ability.get("description") or "").strip()
        ab_text = f"{ab_name}: {ab_desc}"
        ab_lower = ab_text.lower()
        name_lower = ab_name.lower()

        if any(
            skip in name_lower
            for skip in ("resistance", "immunity", "detection", "avoidance", "reflection", "habitat", "appearance", "behavior", "reproduction", "diet")
        ):
            continue

        ab_dice = _extract_dice_from_text(ab_text)

        # 1. Explicit Mental / Psionic Attacks
        if any(
            tok in ab_lower
            for tok in ("mental blast", "psychic blast", "psionic blast", "life leech", "death field", "cryokinesis", "pyrokinesis", "mental attack")
        ):
            m_dmg = ab_dice or ("6" if "life leech" in ab_lower else ("3d6" if "mental blast" in ab_lower else "2d6"))
            _add(
                {
                    "name": ab_name or "Mental Attack",
                    "count": 1,
                    "damage_dice": m_dmg,
                    "attack_type": "mental",
                    "flavor_kind": "psychic",
                    "mental_attack_ms": mental_strength,
                    "special_note": ab_desc[:240] or None,
                }
            )
            continue

        # 2. Explicit Radiation Eyes / Aura / Blast / Beam
        ab_r_int, ab_r_rand = _extract_radiation_from_text(ab_text)
        if ab_r_int is not None or ab_r_rand:
            is_aura = any(tok in ab_lower for tok in ("aura", "burst", "emission", "field"))
            _add(
                {
                    "name": ab_name or "Radiation Attack",
                    "count": 1,
                    "damage_dice": ab_dice or "0",
                    "attack_type": "special" if is_aura else "ranged",
                    "flavor_kind": "radiation",
                    "radiation_intensity": ab_r_int,
                    "radiation_random": ab_r_rand if ab_r_int is None else False,
                    "special_note": ab_desc[:240] or None,
                }
            )
            continue

        # 3. Explicit Poison Bite / Spores / Spit / Spines / Claws
        ab_p_int, ab_p_rand, ab_p_para = _extract_poison_from_text(ab_text)
        if ab_p_int is not None or ab_p_rand:
            if "spit" in ab_lower:
                p_type, p_flavor = "ranged", "spit"
            elif "spore" in ab_lower or "gas" in ab_lower or "cloud" in ab_lower:
                p_type, p_flavor = "ranged", "spore"
            elif "spine" in ab_lower or "sting" in ab_lower or "quill" in ab_lower:
                p_type, p_flavor = "ranged" if "shoot" in ab_lower or "hurl" in ab_lower else "melee", "sting"
            elif "claw" in ab_lower:
                p_type, p_flavor = "melee", "claw"
            else:
                p_type, p_flavor = "melee", "bite"
            _add(
                {
                    "name": ab_name or "Poison Attack",
                    "count": 1,
                    "damage_dice": ab_dice or ("0" if p_flavor in ("spit", "spore") else default_damage_dice),
                    "attack_type": p_type,
                    "flavor_kind": p_flavor,
                    "poison_intensity": ab_p_int,
                    "poison_random": ab_p_rand if ab_p_int is None else False,
                    "poison_paralytic": ab_p_para,
                    "special_note": ab_desc[:240] or None,
                }
            )
            continue

        # 4. Explicit Energy / Electrical / Heat / Sonic / Laser / Acid Attacks
        if "laser" in ab_lower:
            _add(
                {
                    "name": ab_name or "Laser Beam",
                    "count": 1,
                    "damage_dice": ab_dice or "5d6",
                    "attack_type": "ranged",
                    "flavor_kind": "laser",
                    "special_note": ab_desc[:240] or None,
                }
            )
        elif any(tok in ab_lower for tok in ("electrical", "electricity", "lightning", "electric shock")):
            _add(
                {
                    "name": ab_name or "Electrical Shock",
                    "count": 1,
                    "damage_dice": ab_dice or "3d6",
                    "attack_type": "ranged" if any(tok in ab_lower for tok in ("bolt", "arc", "blast", "beam", "range")) else "special",
                    "flavor_kind": "energy",
                    "special_note": ab_desc[:240] or None,
                }
            )
        elif any(tok in ab_lower for tok in ("heat beam", "heat generation", "heat wave", "fire breath", "flame", "thermal blast")):
            _add(
                {
                    "name": ab_name or "Heat Blast",
                    "count": 1,
                    "damage_dice": ab_dice or "4d6",
                    "attack_type": "ranged" if "beam" in ab_lower else "special",
                    "flavor_kind": "energy",
                    "special_note": ab_desc[:240] or None,
                }
            )
        elif "sonic" in ab_lower:
            _add(
                {
                    "name": ab_name or "Sonic Blast",
                    "count": 1,
                    "damage_dice": ab_dice or "3d6",
                    "attack_type": "special",
                    "flavor_kind": "energy",
                    "special_note": ab_desc[:240] or None,
                }
            )
        elif "acid" in ab_lower or "dissolving" in ab_lower:
            _add(
                {
                    "name": ab_name or "Acid Spray",
                    "count": 1,
                    "damage_dice": ab_dice or default_damage_dice,
                    "attack_type": "ranged" if any(tok in ab_lower for tok in ("stream", "spit", "spray", "spurt")) else "special",
                    "flavor_kind": "acid",
                    "special_note": ab_desc[:240] or None,
                }
            )

    if attacks:
        return attacks

    # Single fallback attack inferred from full_text
    flavor_kind = _infer_fallback_flavor_kind(full_text)
    full_lower = full_text.lower()
    if flavor_kind == "psychic":
        attack_type = "mental"
        atk_ms: int | None = mental_strength
        atk_name = "Mental Blast"
    elif flavor_kind == "radiation":
        attack_type = "special" if any(tok in full_lower for tok in ("aura", "burst", "emission")) else "ranged"
        atk_ms = None
        atk_name = "Radiation Blast"
    elif flavor_kind in ("laser", "spit", "spore"):
        attack_type = "ranged"
        atk_ms = None
        atk_name = "Laser Beam" if flavor_kind == "laser" else ("Spore Cloud" if flavor_kind == "spore" else "Venom Spit")
    elif flavor_kind in ("energy", "acid"):
        attack_type = "ranged" if any(tok in full_lower for tok in ("beam", "bolt", "stream", "blast", "blaster")) else "special"
        atk_ms = None
        atk_name = "Acid Attack" if flavor_kind == "acid" else "Energy Attack"
    else:
        attack_type = "melee"
        atk_ms = None
        atk_name = "Attack"

    return [
        _normalize_structured_attack(
            {
                "name": atk_name,
                "count": 1,
                "damage_dice": default_damage_dice,
                "attack_type": attack_type,
                "flavor_kind": flavor_kind,
                "poison_intensity": poison_intensity,
                "poison_random": poison_random,
                "poison_paralytic": poison_paralytic,
                "radiation_intensity": radiation_intensity,
                "radiation_random": radiation_random,
                "mental_attack_ms": atk_ms,
                "special_note": None,
            }
        )
    ]


def parse_creature_combat_profile(creature: dict[str, Any]) -> dict[str, Any]:
    """Extract combat AC, HD, DX, morale, Energy Screen, structured attacks, Mental Strength, immunities, and hazards."""
    stats = creature.get("stats", {})
    raw_cp = creature.get("combat_profile")
    dexterity = _parse_creature_dexterity(creature)
    energy_screen_hp = _parse_creature_energy_screen_hp(creature)

    if isinstance(raw_cp, dict):
        armor_class = _clamp(
            int(raw_cp.get("armor_class", _parse_leading_int(stats.get("armor_class"), 10))),
            1,
            10,
        )
        hit_dice = max(
            1,
            int(raw_cp.get("hit_dice", _parse_creature_hd(stats.get("hit_dice")))),
        )
        mental_strength = _clamp(int(raw_cp.get("mental_strength", 10)), 3, 18)
        morale_val = int(raw_cp["morale"]) if raw_cp.get("morale") is not None else 8
        attack_mode = (
            "choose"
            if str(raw_cp.get("attack_mode", "all")).strip().lower() == "choose"
            else "all"
        )
        raw_attacks = raw_cp.get("attacks") or []
        attacks = [
            _normalize_structured_attack(a)
            for a in raw_attacks
            if isinstance(a, dict)
        ]
        if not attacks:
            ability_chunks = [
                f"{ability.get('name', '')}: {ability.get('description', '')}"
                for ability in creature.get("special_abilities", [])
                if isinstance(ability, dict)
            ]
            fallback_text = " ".join([str(creature.get("description", "")), *ability_chunks])
            fb_dmg = _extract_dice_from_text(fallback_text, default="1d6") or "1d6"
            fb_p_int, fb_p_rand, fb_p_para = _extract_poison_from_text(fallback_text)
            fb_r_int, fb_r_rand = _extract_radiation_from_text(fallback_text)
            attacks = _synthesize_fallback_attacks(
                creature,
                fallback_text,
                fb_dmg,
                mental_strength,
                fb_p_int,
                fb_p_rand,
                fb_p_para,
                fb_r_int,
                fb_r_rand,
            )

        immunities = [
            str(tag).strip().lower()
            for tag in raw_cp.get("immunities", [])
            if str(tag).strip()
        ]
        resistances = [
            str(r).strip()
            for r in raw_cp.get("resistances", [])
            if str(r).strip()
        ]
        special_tactics = str(raw_cp.get("special_tactics") or "").strip()

        # Backwards-compatible summary keys derived from structured attacks
        damage_dice = next(
            (a["damage_dice"] for a in attacks if a["damage_dice"] not in ("0", "")),
            attacks[0]["damage_dice"] or "1d6",
        )
        poison_intensity = next(
            (a["poison_intensity"] for a in attacks if a["poison_intensity"] is not None),
            None,
        )
        poison_random = any(a["poison_random"] for a in attacks)
        poison_paralytic = any(a["poison_paralytic"] for a in attacks)
        radiation_intensity = next(
            (a["radiation_intensity"] for a in attacks if a["radiation_intensity"] is not None),
            None,
        )
        radiation_random = any(a["radiation_random"] for a in attacks)
        hazards = _summarize_hazards_from_attacks(attacks)

        return {
            "armor_class": armor_class,
            "hit_dice": hit_dice,
            "damage_dice": damage_dice,
            "mental_strength": mental_strength,
            "dexterity": dexterity,
            "morale": morale_val,
            "energy_screen_hp": energy_screen_hp,
            "attack_mode": attack_mode,
            "attacks": attacks,
            "immunities": immunities,
            "resistances": resistances,
            "special_tactics": special_tactics,
            "poison_intensity": poison_intensity,
            "poison_random": poison_random,
            "poison_paralytic": poison_paralytic,
            "radiation_intensity": radiation_intensity,
            "radiation_random": radiation_random,
            "hazards": hazards,
            "attacks_summary": _format_attacks_summary(hit_dice, attack_mode, attacks, hazards),
        }

    # Regex fallback when creature entry lacks structured combat_profile
    armor_class = _clamp(_parse_leading_int(stats.get("armor_class"), 10), 1, 10)
    hit_dice = _parse_creature_hd(stats.get("hit_dice"))

    ability_chunks = []
    for ability in creature.get("special_abilities", []):
        if isinstance(ability, dict):
            ability_chunks.append(
                f"{ability.get('name', '')}: {ability.get('description', '')}"
            )
    full_text = " ".join([str(creature.get("description", "")), *ability_chunks])

    # Extract attack damage dice (prefer explicit damage mentions, skip intensity rolls)
    damage_dice = _extract_dice_from_text(full_text, default="1d6") or "1d6"

    # Extract Mental Strength (default 10)
    ms_match = _MS_RE.search(full_text)
    raw_ms = (
        ms_match.group(1) or ms_match.group(2) or ms_match.group(3)
        if ms_match
        else None
    )
    mental_strength = _clamp(int(raw_ms), 3, 18) if raw_ms else 10

    # Extract Poison & Radiation attack intensities (ignoring resistance/immunity)
    poison_intensity, poison_random, poison_paralytic = _extract_poison_from_text(full_text)
    radiation_intensity, radiation_random = _extract_radiation_from_text(full_text)

    synthesized_attacks = _synthesize_fallback_attacks(
        creature,
        full_text,
        damage_dice,
        mental_strength,
        poison_intensity,
        poison_random,
        poison_paralytic,
        radiation_intensity,
        radiation_random,
    )
    # Reconcile top-level summary fields with synthesized attacks
    damage_dice = next(
        (a["damage_dice"] for a in synthesized_attacks if a["damage_dice"] not in ("0", "")),
        synthesized_attacks[0]["damage_dice"] or damage_dice,
    )
    if poison_intensity is None:
        poison_intensity = next(
            (a["poison_intensity"] for a in synthesized_attacks if a["poison_intensity"] is not None),
            None,
        )
    poison_random = poison_random or any(a["poison_random"] for a in synthesized_attacks)
    poison_paralytic = poison_paralytic or any(a["poison_paralytic"] for a in synthesized_attacks)
    if radiation_intensity is None:
        radiation_intensity = next(
            (a["radiation_intensity"] for a in synthesized_attacks if a["radiation_intensity"] is not None),
            None,
        )
    radiation_random = radiation_random or any(a["radiation_random"] for a in synthesized_attacks)
    hazards = _summarize_hazards_from_attacks(synthesized_attacks)
    attack_mode = "choose" if len(synthesized_attacks) > 1 else "all"

    return {
        "armor_class": armor_class,
        "hit_dice": hit_dice,
        "damage_dice": damage_dice,
        "mental_strength": mental_strength,
        "dexterity": dexterity,
        "morale": 8,
        "energy_screen_hp": energy_screen_hp,
        "attack_mode": attack_mode,
        "attacks": synthesized_attacks,
        "immunities": [],
        "resistances": [],
        "special_tactics": "",
        "poison_intensity": poison_intensity,
        "poison_random": poison_random,
        "poison_paralytic": poison_paralytic,
        "radiation_intensity": radiation_intensity,
        "radiation_random": radiation_random,
        "hazards": hazards,
        "attacks_summary": _format_attacks_summary(hit_dice, attack_mode, synthesized_attacks, hazards),
    }


def _normalize_item_name(name: str) -> str:
    stripped = _PAREN_STRIP_RE.sub(" ", str(name or "").lower())
    cleaned = _NON_ALNUM_RE.sub(" ", stripped).strip()
    return cleaned


def _depluralize_phrase(phrase: str) -> str:
    words = phrase.split()
    out: list[str] = []
    for word in words:
        if len(word) > 4 and word.endswith("es") and word[-3] in ("s", "x", "z"):
            out.append(word[:-2])
        elif len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            out.append(word[:-1])
        else:
            out.append(word)
    return " ".join(out)


def _catalog_weapon_to_dict(item: dict[str, Any], single_use: bool = False) -> dict[str, Any]:
    max_shots = 1 if single_use else item.get("max_shots")
    return {
        "id": str(item["id"]),
        "name": str(item["name"]),
        "weapon_class": int(item["weapon_class"]),
        "damage_dice": str(item["damage_dice"]),
        "damage_large": item.get("damage_large"),
        "range_m": item.get("range_m"),
        "is_ranged": True if single_use else bool(item.get("is_ranged", False)),
        "is_powered": bool(item.get("is_powered", False)),
        "shots_remaining": max_shots,
        "max_shots": max_shots,
        "fatigue_key": None if single_use else item.get("fatigue_key"),
        "notes": str(item.get("notes", ""))[:500],
        "image_url": item.get("image_url"),
    }


def _is_throwable_catalog_weapon(item: dict[str, Any]) -> bool:
    cat = str(item.get("category", "")).lower()
    item_id = str(item.get("id", "")).lower()
    if cat in _THROWABLE_CATEGORIES:
        return True
    if item.get("max_shots") == 1:
        return True
    return any(tok in item_id for tok in ("grenade", "bomb", "missile", "damage-pack"))


def _rule_weapon_to_dict(rule: dict[str, Any], single_use: bool = False) -> dict[str, Any]:
    max_shots = 1 if single_use else None
    dmg = str(rule.get("damage_dice") or "").strip()
    if not dmg:
        if rule.get("mutation_bomb"):
            dmg = "2d6"
        elif rule.get("instant_kill"):
            dmg = "Instant death"
        elif rule.get("tear_gas_turns"):
            dmg = "Tear gas"
        elif rule.get("stun_turns"):
            dmg = "Stun"
        elif rule.get("poison_intensity") or rule.get("poison_random"):
            dmg = "Poison"
        elif rule.get("radiation_intensity"):
            dmg = "Radiation"
        elif rule.get("negation_effect"):
            dmg = "Negation"
        else:
            dmg = "1d6"
    return {
        "id": str(rule["id"]),
        "name": str(rule["name"]),
        "weapon_class": int(rule.get("weapon_class") or 8),
        "damage_dice": dmg,
        "damage_large": None,
        "range_m": None,
        "is_ranged": True if single_use else False,
        "is_powered": False,
        "shots_remaining": max_shots,
        "max_shots": max_shots,
        "fatigue_key": None,
        "notes": str(rule.get("summary", ""))[:500],
        "image_url": None,
    }


def get_usable_combat_inventory(
    character: CharacterSheet,
    data: GameData,
) -> list[dict[str, Any]]:
    """Classify character inventory items usable during Combat Arena play."""
    catalog = get_outfitter_catalog(data)

    weapons_by_id: dict[str, dict[str, Any]] = {}
    armors_by_id: dict[str, dict[str, Any]] = {}
    # (normalized_key, kind, item_id)
    candidates: list[tuple[str, str, str]] = []

    for group in ("primitive_weapons", "artifact_weapons"):
        for item in catalog.get(group, []):
            item_id = str(item["id"])
            weapons_by_id[item_id] = item
            id_norm = _normalize_item_name(item_id)
            name_norm = _normalize_item_name(item["name"])
            for variant in {id_norm, name_norm, _depluralize_phrase(name_norm)}:
                if variant:
                    candidates.append((variant, "weapon", item_id))

    for group in ("primitive_armors", "artifact_armors"):
        for item in catalog.get(group, []):
            item_id = str(item["id"])
            armors_by_id[item_id] = item
            id_norm = _normalize_item_name(item_id)
            name_norm = _normalize_item_name(item["name"])
            for variant in {id_norm, name_norm, _depluralize_phrase(name_norm)}:
                if variant:
                    candidates.append((variant, "armor", item_id))

    # Sort longest match first so e.g. "laser rifle" beats "rifle" and "two handed sword" beats "sword"
    candidates.sort(key=lambda entry: len(entry[0]), reverse=True)

    has_depleted_powered = any(
        w.is_powered
        and w.max_shots is not None
        and int(w.max_shots) > 0
        and w.shots_remaining is not None
        and int(w.shots_remaining) < int(w.max_shots)
        for w in character.equipped_weapons
    )
    has_depleted_unpowered = any(
        (not w.is_powered)
        and w.max_shots is not None
        and int(w.max_shots) > 0
        and w.shots_remaining is not None
        and int(w.shots_remaining) < int(w.max_shots)
        for w in character.equipped_weapons
    )

    usable: list[dict[str, Any]] = []
    for idx, inv_item in enumerate(character.inventory):
        if inv_item.quantity <= 0:
            continue

        raw_name = str(inv_item.name or "").strip()
        if not raw_name:
            continue

        norm = _normalize_item_name(raw_name)
        norm_sing = _depluralize_phrase(norm)
        if not norm or norm in ("rest 1 day", "rest day", "rest"):
            continue

        # 1. Medical items (Medi-Kit & Stim Dose preserved with canonical IDs for backwards compatibility)
        if (
            "medi kit" in norm
            or "medikit" in norm
            or "med kit" in norm
            or "medical kit" in norm
            or "trauma kit" in norm
        ):
            usable.append(
                {
                    "inventory_index": idx,
                    "item_uid": inv_item.item_uid,
                    "inventory_name": raw_name,
                    "quantity": inv_item.quantity,
                    "notes": inv_item.notes,
                    "usable_type": "medi_kit",
                    "action_type": "heal",
                    "combat_role": "medical_heal",
                    "catalog_id": "medi_kit",
                    "display_name": "Medi-Kit",
                    "image_url": "/assets/images/items/medi-kit.webp",
                    "summary": "Restores 3d6 HP",
                    "weapon": None,
                }
            )
            continue

        if (
            "stim dose" in norm
            or "stimdose" in norm
            or "stimulant dose" in norm
            or "stim pack" in norm
        ):
            usable.append(
                {
                    "inventory_index": idx,
                    "item_uid": inv_item.item_uid,
                    "inventory_name": raw_name,
                    "quantity": inv_item.quantity,
                    "notes": inv_item.notes,
                    "usable_type": "stim_dose",
                    "action_type": "buff",
                    "combat_role": "medical_buff",
                    "catalog_id": "stim_dose",
                    "display_name": "Stim Dose",
                    "image_url": "/assets/images/items/stim-dose.webp",
                    "summary": "+3 PS, +1 DX for 1 hour",
                    "weapon": None,
                }
            )
            continue

        # 1b. 1978 Energy Cells & Ammo Clips (only surface when a matching depleted weapon is equipped)
        is_cell, is_reusable_cell = is_energy_cell_item(raw_name)
        if is_cell and has_depleted_powered:
            usable.append(
                {
                    "inventory_index": idx,
                    "item_uid": inv_item.item_uid,
                    "inventory_name": raw_name,
                    "quantity": inv_item.quantity,
                    "notes": inv_item.notes,
                    "usable_type": "reload_cell",
                    "action_type": "reload",
                    "combat_role": "reload_cell",
                    "catalog_id": "energy_cell_reusable" if is_reusable_cell else "energy_cell",
                    "display_name": raw_name,
                    "image_url": None,
                    "reusable": is_reusable_cell,
                    "reusable_cell": is_reusable_cell,
                    "summary": (
                        "Recharges powered weapon (reusable; not consumed)"
                        if is_reusable_cell
                        else "Recharges powered weapon (consumes 1)"
                    ),
                    "weapon": None,
                }
            )
            continue
        if is_ammo_clip_item(raw_name) and has_depleted_unpowered:
            usable.append(
                {
                    "inventory_index": idx,
                    "item_uid": inv_item.item_uid,
                    "inventory_name": raw_name,
                    "quantity": inv_item.quantity,
                    "notes": inv_item.notes,
                    "usable_type": "reload_ammo",
                    "action_type": "reload",
                    "combat_role": "reload_ammo",
                    "catalog_id": "ammo_clip",
                    "display_name": raw_name,
                    "image_url": None,
                    "summary": "Reloads unpowered weapon (consumes 1)",
                    "weapon": None,
                }
            )
            continue

        # 2. Check full 1E combat catalog (artifacts & common gear)
        catalog_rule = (
            get_artifact_combat_rule(raw_name)
            or get_artifact_combat_rule(norm)
            or get_artifact_combat_rule(norm_sing)
            or get_common_gear_combat_rule(raw_name)
            or get_common_gear_combat_rule(norm)
            or get_common_gear_combat_rule(norm_sing)
        )
        if catalog_rule is not None:
            role = str(catalog_rule.get("combat_role", "non_combat"))
            if role == "non_combat":
                # Explicitly excluded non-combat artifact (vehicles, batteries, rations, chambers, etc.)
                continue

            rule_id = str(catalog_rule["id"])
            if role == "medical_heal":
                usable.append(
                    {
                        "inventory_index": idx,
                        "item_uid": inv_item.item_uid,
                        "inventory_name": raw_name,
                        "quantity": inv_item.quantity,
                        "notes": inv_item.notes,
                        "usable_type": "medical_heal",
                        "action_type": "heal",
                        "combat_role": role,
                        "catalog_id": rule_id,
                        "display_name": str(catalog_rule["name"]),
                        "image_url": None,
                        "summary": str(catalog_rule["summary"]),
                        "weapon": None,
                    }
                )
                continue

            if role == "medical_cure":
                usable.append(
                    {
                        "inventory_index": idx,
                        "item_uid": inv_item.item_uid,
                        "inventory_name": raw_name,
                        "quantity": inv_item.quantity,
                        "notes": inv_item.notes,
                        "usable_type": "medical_cure",
                        "action_type": "cure",
                        "combat_role": role,
                        "catalog_id": rule_id,
                        "display_name": str(catalog_rule["name"]),
                        "image_url": None,
                        "summary": str(catalog_rule["summary"]),
                        "weapon": None,
                    }
                )
                continue

            if role == "medical_buff":
                usable.append(
                    {
                        "inventory_index": idx,
                        "item_uid": inv_item.item_uid,
                        "inventory_name": raw_name,
                        "quantity": inv_item.quantity,
                        "notes": inv_item.notes,
                        "usable_type": "medical_buff",
                        "action_type": "buff",
                        "combat_role": role,
                        "catalog_id": rule_id,
                        "display_name": str(catalog_rule["name"]),
                        "image_url": None,
                        "summary": str(catalog_rule["summary"]),
                        "weapon": None,
                    }
                )
                continue

            if role == "defensive_device":
                usable.append(
                    {
                        "inventory_index": idx,
                        "item_uid": inv_item.item_uid,
                        "inventory_name": raw_name,
                        "quantity": inv_item.quantity,
                        "notes": inv_item.notes,
                        "usable_type": "defensive_device",
                        "action_type": "defensive",
                        "combat_role": role,
                        "catalog_id": rule_id,
                        "display_name": str(catalog_rule["name"]),
                        "image_url": None,
                        "summary": str(catalog_rule["summary"]),
                        "weapon": None,
                    }
                )
                continue

            if role in ("throwable_aoe", "throwable_single"):
                cat_w = weapons_by_id.get(rule_id)
                weapon_dict = (
                    _catalog_weapon_to_dict(cat_w, single_use=True)
                    if cat_w is not None
                    else _rule_weapon_to_dict(catalog_rule, single_use=True)
                )
                is_aoe = role == "throwable_aoe" or int(catalog_rule.get("aoe_max_targets", 1)) > 1
                summary = (
                    f"WC {cat_w['weapon_class']} · {cat_w['damage_dice']} (Single-use)"
                    if cat_w is not None
                    else str(catalog_rule["summary"])
                )
                usable.append(
                    {
                        "inventory_index": idx,
                        "item_uid": inv_item.item_uid,
                        "inventory_name": raw_name,
                        "quantity": inv_item.quantity,
                        "notes": inv_item.notes,
                        "usable_type": "throwable",
                        "action_type": "throw_aoe" if is_aoe else "throw",
                        "combat_role": role,
                        "catalog_id": rule_id,
                        "display_name": str(cat_w["name"] if cat_w is not None else catalog_rule["name"]),
                        "image_url": cat_w.get("image_url") if cat_w is not None else None,
                        "summary": summary,
                        "weapon": weapon_dict,
                    }
                )
                continue

        # 3. Explicit alias match against outfitter weapons/armor
        matched_kind: str | None = None
        matched_id: str | None = None

        alias_target = _EXPLICIT_ITEM_ALIASES.get(norm) or _EXPLICIT_ITEM_ALIASES.get(norm_sing)
        if alias_target:
            if alias_target in weapons_by_id:
                matched_kind, matched_id = "weapon", alias_target
            elif alias_target in armors_by_id:
                matched_kind, matched_id = "armor", alias_target

        # 4. Exact normalized catalog match
        if matched_id is None:
            for key, kind, cid in candidates:
                if norm == key or norm_sing == key:
                    matched_kind, matched_id = kind, cid
                    break

        # 5. Whole-phrase containment match (for e.g. "Ancient Fragmentation Grenade", "Rusty Long Sword")
        if matched_id is None:
            padded = f" {norm} "
            padded_sing = f" {norm_sing} "
            for key, kind, cid in candidates:
                if len(key) < 4:
                    continue
                needle = f" {key} "
                if needle in padded or needle in padded_sing:
                    matched_kind, matched_id = kind, cid
                    break

        if matched_kind == "weapon" and matched_id is not None:
            cat_weapon = weapons_by_id[matched_id]
            art_rule = get_artifact_combat_rule(matched_id) or get_common_gear_combat_rule(matched_id)
            is_throwable = _is_throwable_catalog_weapon(cat_weapon) or (
                art_rule is not None and art_rule.get("combat_role") in ("throwable_aoe", "throwable_single")
            )
            usable_type = "throwable" if is_throwable else "equip_weapon"
            is_aoe = bool(
                is_throwable
                and art_rule is not None
                and (
                    art_rule.get("combat_role") == "throwable_aoe"
                    or int(art_rule.get("aoe_max_targets", 1)) > 1
                )
            )
            action_type = ("throw_aoe" if is_aoe else "throw") if is_throwable else "equip_weapon"
            weapon_dict = _catalog_weapon_to_dict(cat_weapon, single_use=is_throwable)
            if is_throwable:
                summary = f"WC {cat_weapon['weapon_class']} · {cat_weapon['damage_dice']} (Single-use)"
                usable.append(
                    {
                        "inventory_index": idx,
                        "item_uid": inv_item.item_uid,
                        "inventory_name": raw_name,
                        "quantity": inv_item.quantity,
                        "notes": inv_item.notes,
                        "usable_type": usable_type,
                        "action_type": action_type,
                        "combat_role": (
                            str(art_rule["combat_role"])
                            if art_rule is not None
                            else "throwable_aoe"
                        ),
                        "catalog_id": matched_id,
                        "display_name": str(cat_weapon["name"]),
                        "image_url": cat_weapon.get("image_url"),
                        "summary": summary,
                        "weapon": weapon_dict,
                    }
                )
            else:
                parsed_shots, parsed_max = parse_shots_from_notes(inv_item.notes)
                eff_max = (
                    inv_item.max_shots
                    if inv_item.max_shots is not None
                    else (parsed_max if parsed_max is not None else cat_weapon.get("max_shots"))
                )
                eff_shots = (
                    inv_item.shots_remaining
                    if inv_item.shots_remaining is not None
                    else (parsed_shots if parsed_shots is not None else eff_max)
                )
                if eff_shots is not None and eff_max is not None:
                    eff_shots = max(0, min(int(eff_max), int(eff_shots)))
                weapon_dict["shots_remaining"] = eff_shots
                weapon_dict["max_shots"] = eff_max
                if eff_shots is not None and eff_max is not None:
                    shots_txt = f" · {eff_shots}/{eff_max} shots"
                elif eff_shots is not None:
                    shots_txt = f" · {eff_shots} shots"
                else:
                    shots_txt = ""
                summary = f"WC {cat_weapon['weapon_class']} · {cat_weapon['damage_dice']}{shots_txt}"
                usable.append(
                    {
                        "inventory_index": idx,
                        "item_uid": inv_item.item_uid,
                        "inventory_name": raw_name,
                        "quantity": inv_item.quantity,
                        "notes": inv_item.notes,
                        "usable_type": usable_type,
                        "action_type": action_type,
                        "combat_role": (
                            str(art_rule["combat_role"])
                            if art_rule is not None
                            else "weapon"
                        ),
                        "catalog_id": matched_id,
                        "display_name": str(cat_weapon["name"]),
                        "image_url": cat_weapon.get("image_url"),
                        "summary": summary,
                        "shots_remaining": eff_shots,
                        "max_shots": eff_max,
                        "weapon": weapon_dict,
                    }
                )
        elif matched_kind == "armor" and matched_id is not None:
            cat_armor = armors_by_id[matched_id]
            powered_txt = " (Powered)" if cat_armor.get("is_powered") else ""
            usable.append(
                {
                    "inventory_index": idx,
                    "item_uid": inv_item.item_uid,
                    "inventory_name": raw_name,
                    "quantity": inv_item.quantity,
                    "notes": inv_item.notes,
                    "usable_type": "equip_armor",
                    "action_type": "equip_armor",
                    "combat_role": "armor",
                    "catalog_id": matched_id,
                    "display_name": str(cat_armor["name"]),
                    "image_url": cat_armor.get("image_url"),
                    "summary": f"Base AC {cat_armor['base_ac']}{powered_txt}",
                    "weapon": None,
                }
            )

    stacked: list[dict[str, Any]] = []
    stack_map: dict[
        tuple[str, str, str, str | None, int | None, int | None],
        dict[str, Any],
    ] = {}
    for entry in usable:
        condition_label, condition_chance = parse_condition_from_notes(str(entry.get("notes") or ""))
        entry["condition_label"] = condition_label
        entry["condition_chance"] = condition_chance
        shots_pair = (entry.get("shots_remaining"), entry.get("max_shots"))
        is_distinct_weapon = entry.get("usable_type") == "equip_weapon" and (
            shots_pair != (None, None) or condition_label is not None
        )
        stack_key = (
            str(entry["catalog_id"]),
            str(entry["inventory_name"]).strip().lower(),
            str(entry["action_type"]),
            condition_label,
            shots_pair[0],
            shots_pair[1],
        )
        existing = None if is_distinct_weapon else stack_map.get(stack_key)
        if existing is not None:
            existing["quantity"] = int(existing["quantity"]) + int(entry["quantity"])
            existing["stacked_indices"].append(int(entry["inventory_index"]))
            existing["stacked_uids"].append(str(entry.get("item_uid") or ""))
        else:
            entry["stacked_indices"] = [int(entry["inventory_index"])]
            entry["stacked_uids"] = [str(entry.get("item_uid") or "")]
            if not is_distinct_weapon:
                stack_map[stack_key] = entry
            stacked.append(entry)

    return stacked


def start_combat(
    data: GameData,
    creature_slug: str,
    character: CharacterSheet | None = None,
    wild: bool = False,
    encounter_individuals: list[dict[str, Any]] | None = None,
    rng: random.Random | None = None,
    custom_creature: dict[str, Any] | None = None,
    terrain: str | None = None,
    weather_id: str | None = None,
    scene_image: str | None = None,
    is_vault_delve: bool = False,
    vault_room_role: str | None = None,
) -> dict[str, Any]:
    """Initialize a Gamma World 1E Combat Arena encounter."""
    creature = custom_creature if custom_creature is not None else get_creature(data, creature_slug)
    if creature is None:
        raise ValueError(f"Creature '{creature_slug}' not found")

    generator = rng if rng is not None else random.Random()
    profile = parse_creature_combat_profile(creature)
    combat_modifiers = (
        compute_character_combat_modifiers(character) if character is not None else None
    )

    is_robot = (
        creature.get("workshop_kind") == "robot"
        or creature.get("security_stage") is not None
    )
    robot_clearance = (
        evaluate_robot_clearance(character, creature.get("security_stage"))
        if is_robot
        else None
    )

    if encounter_individuals:
        normalized_individuals: list[dict[str, Any]] = []
        for idx, raw_ind in enumerate(encounter_individuals, start=1):
            raw_hp = raw_ind.get("hp", raw_ind.get("max_hp", 1))
            hp_val = max(1, int(raw_hp))
            ind_index = int(raw_ind.get("index", idx))
            normalized_individuals.append(
                {
                    "index": ind_index,
                    "hp": hp_val,
                    "rolls": list(raw_ind.get("rolls", [])),
                }
            )
        count = len(normalized_individuals)
        stats = creature.get("stats", {})
        encounter = {
            "count": count,
            "wild": wild,
            "has_wild_variant": "wild" in str(stats.get("number_appearing", "")).lower(),
            "number_appearing_expr": str(stats.get("number_appearing", "1")),
            "hit_dice_expr": str(stats.get("hit_dice", "1")),
            "individuals": normalized_individuals,
            "total_hp": sum(ind["hp"] for ind in normalized_individuals),
            "preserved_handoff": True,
        }
    else:
        encounter = roll_creature_encounter(creature, rng=generator, wild=wild)
        encounter["preserved_handoff"] = False

    count = encounter["count"]
    enemy_energy_screen_hp = _parse_creature_energy_screen_hp(creature)
    monsters: list[dict[str, Any]] = [
        {
            "index": ind["index"],
            "label": f"{creature['name']} #{ind['index']}" if count > 1 else creature["name"],
            "max_hp": ind["hp"],
            "current_hp": ind["hp"],
            "alive": True,
            "ac": profile["armor_class"],
            "stunned_turns": 0,
            "tear_gas_turns": 0,
            "energy_screen_hp": enemy_energy_screen_hp,
            "energy_screen_max_hp": enemy_energy_screen_hp,
        }
        for ind in encounter["individuals"]
    ]

    player_dx = character.attributes.dexterity if character is not None else 10
    initiative_bonus = int(combat_modifiers["initiative_bonus"]) if combat_modifiers else 0
    if robot_clearance is not None and robot_clearance.get("applicable"):
        initiative_bonus += int(robot_clearance.get("initiative_bonus") or 0)
    effective_player_dx = player_dx + initiative_bonus
    enemy_dexterity = _parse_creature_dexterity(creature)
    enemy_dx_bonus = _dx_initiative_modifier(enemy_dexterity)
    monster_dx = enemy_dexterity
    player_tiebreaker = roll_dice(1, 6, rng=generator)
    monster_tiebreaker = roll_dice(1, 6, rng=generator)

    dx_label = (
        f"Player DX {player_dx}{initiative_bonus:+d} ({effective_player_dx})"
        if initiative_bonus != 0
        else f"Player DX {player_dx}"
    )
    monster_dx_label = (
        f"Monster DX {monster_dx} ({enemy_dx_bonus:+d})"
        if enemy_dx_bonus != 0
        else f"Monster DX {monster_dx}"
    )

    if effective_player_dx > monster_dx:
        first_actor = "player"
        init_note = f"{dx_label} > {monster_dx_label}: Player acts first."
    elif monster_dx > effective_player_dx:
        first_actor = "monster"
        init_note = f"{monster_dx_label} > {dx_label}: Monsters act first."
    elif player_tiebreaker >= monster_tiebreaker:
        first_actor = "player"
        init_note = (
            f"DX tied at {effective_player_dx} (1d6 tiebreaker: Player {player_tiebreaker} vs "
            f"Monster {monster_tiebreaker}): Player acts first."
        )
    else:
        first_actor = "monster"
        init_note = (
            f"DX tied at {effective_player_dx} (1d6 tiebreaker: Player {player_tiebreaker} vs "
            f"Monster {monster_tiebreaker}): Monsters act first."
        )

    usable_inventory = (
        get_usable_combat_inventory(character, data) if character is not None else []
    )
    companion_robot = get_active_companion_robot(character) if character is not None else None

    character_snapshot: dict[str, Any] | None = None
    if character is not None:
        equipped_weapons_snapshot = [w.model_dump(mode="json") for w in character.equipped_weapons]
        if character.equipped_armor is not None:
            armor_rule = (
                get_artifact_combat_rule(character.equipped_armor.id)
                or get_artifact_combat_rule(character.equipped_armor.name)
            )
            built_in = armor_rule.get("built_in_weapon") if armor_rule else None
            if isinstance(built_in, dict):
                built_in_id = str(built_in.get("id", "")).strip().lower()
                already_present = any(
                    str(w.get("id", "")).strip().lower() == built_in_id
                    for w in equipped_weapons_snapshot
                )
                if built_in_id and not already_present:
                    equipped_weapons_snapshot.append(
                        EquippedWeapon.model_validate(built_in).model_dump(mode="json")
                    )

        character_snapshot = {
            "id": character.id,
            "name": character.name,
            "current_hp": character.current_hp,
            "max_hp": character.max_hp,
            "armor_class": character.armor_class,
            "dexterity": character.attributes.dexterity,
            "physical_strength": character.attributes.physical_strength,
            "constitution": character.attributes.constitution,
            "mental_strength": character.attributes.mental_strength,
            "equipped_weapons": equipped_weapons_snapshot,
            "equipped_armor": (
                character.equipped_armor.model_dump(mode="json")
                if character.equipped_armor is not None
                else None
            ),
            "equipped_shield": character.equipped_shield,
            "has_total_carapace": has_total_carapace(character.physical_mutations),
            "combat_modifiers": combat_modifiers,
            "inventory": [i.model_dump(mode="json") for i in character.inventory],
            "usable_inventory": usable_inventory,
        }

    setup_mechanics = (
        f"Encountered {count}x {creature['name']} (AC {profile['armor_class']}, "
        f"HD {profile['hit_dice']}, MS {profile['mental_strength']}, "
        f"Damage {profile['damage_dice']})."
    )
    log = [setup_mechanics, init_note]

    flavor_rng = random.Random(generator.getrandbits(32))
    opening_flavor = narrate_combat_start(
        creature_name=creature["name"],
        count=count,
        first_actor=first_actor,
        rng=flavor_rng,
    )
    log_entries = [
        {
            "tone": "info",
            "flavor": opening_flavor,
            "mechanics": setup_mechanics,
            "text": setup_mechanics,
        },
        {
            "tone": "ok" if first_actor == "player" else "warn",
            "flavor": (
                "You seize initiative and act first!"
                if first_actor == "player"
                else f"{creature['name']} wins initiative and moves first!"
            ),
            "mechanics": init_note,
            "text": init_note,
        },
    ]

    if robot_clearance is not None and robot_clearance.get("applicable"):
        rc_status = str(robot_clearance.get("status") or "hostile")
        rc_stage = robot_clearance.get("robot_stage")
        rc_summary = str(robot_clearance.get("summary") or "")
        rc_bonus = int(robot_clearance.get("initiative_bonus") or 0)
        rc_mechanics = f"Stage {rc_stage} I.D. Security Check ({rc_status.upper()}): {rc_summary}"
        if rc_status == "authorized":
            rc_tone = "ok"
            rc_flavor = (
                f"{creature['name']} scans your Stage {robot_clearance.get('explorer_stage_id')} I.D. "
                f"and shifts to standby authority (+{rc_bonus} initiative)."
            )
        elif rc_status == "cautious":
            rc_tone = "warn"
            rc_flavor = (
                f"{creature['name']} registers a Pure Strain Human biometric signature and pauses "
                f"to issue a security challenge (+{rc_bonus} initiative)."
            )
        else:
            rc_tone = "danger"
            rc_flavor = (
                f"{creature['name']}'s optic sensors flare crimson as its Stage {rc_stage} security "
                "protocol flags an unauthorized target!"
            )
        log.append(rc_mechanics)
        log_entries.append(
            {
                "tone": rc_tone,
                "flavor": rc_flavor,
                "mechanics": rc_mechanics,
                "text": rc_mechanics,
            }
        )

    if companion_robot is not None:
        explorer_label = (character.name if character is not None else None) or "Explorer"
        screen_note = (
            f", Screen {companion_robot['energy_screen_hp']}/{companion_robot['energy_screen_max_hp']} HP"
            if int(companion_robot.get("energy_screen_max_hp") or 0) > 0
            else ""
        )
        comp_mechanics = (
            f"Companion Robot {companion_robot['name']} deployed "
            f"(AC {companion_robot['armor_class']}, HD {companion_robot['hit_dice']}, "
            f"{companion_robot['current_hp']}/{companion_robot['max_hp']} HP{screen_note})."
        )
        comp_flavor = narrate_companion_start(
            companion_robot["name"],
            explorer_label,
            rng=flavor_rng,
        )
        log.append(comp_mechanics)
        log_entries.append(
            {
                "tone": "ok",
                "flavor": comp_flavor,
                "mechanics": comp_mechanics,
                "text": comp_mechanics,
            }
        )

    tactical_rng = random.Random(generator.getrandbits(32))
    tactical_arena = build_tactical_arena_context(
        terrain=terrain,
        weather_id=weather_id,
        scene_image=scene_image,
        is_vault_delve=is_vault_delve,
        vault_room_role=vault_room_role,
        rng=tactical_rng,
    )

    return {
        "combat_id": uuid.uuid4().hex[:16],
        "creature": creature,
        "is_custom": bool(creature.get("is_custom", False)),
        "workshop_kind": creature.get("workshop_kind"),
        "security_stage": creature.get("security_stage"),
        "robot_clearance": robot_clearance,
        "companion_robot": companion_robot,
        "profile": profile,
        "tactical_arena": tactical_arena,
        "encounter": {
            "count": count,
            "wild": encounter["wild"],
            "has_wild_variant": encounter["has_wild_variant"],
            "number_appearing_expr": encounter["number_appearing_expr"],
            "hit_dice_expr": encounter["hit_dice_expr"],
            "total_hp": encounter["total_hp"],
            "preserved_handoff": bool(encounter.get("preserved_handoff", False)),
        },
        "monsters": monsters,
        "total_initial_count": count,
        "melee_round": 1,
        "initiative": {
            "player_dx": player_dx,
            "initiative_bonus": initiative_bonus,
            "effective_player_dx": effective_player_dx,
            "monster_dx": monster_dx,
            "enemy_dexterity": enemy_dexterity,
            "enemy_dx_bonus": enemy_dx_bonus,
            "player_tiebreaker": player_tiebreaker,
            "monster_tiebreaker": monster_tiebreaker,
            "first_actor": first_actor,
            "note": init_note,
        },
        "combat_modifiers": combat_modifiers,
        "character": character_snapshot,
        "usable_inventory": usable_inventory,
        "log": log,
        "log_entries": log_entries,
    }


def compute_weapon_fatigue_penalty(
    data: GameData,
    weapon: EquippedWeapon,
    melee_round: int,
    physical_strength: int,
    *,
    fatigue_relief: int = 0,
    ignore_fatigue: bool = False,
) -> int:
    """Compute positive fatigue penalty magnitude for a weapon on a given melee round."""
    if ignore_fatigue or weapon.is_powered or not weapon.fatigue_key or melee_round < 1:
        return 0
    matrices = data.matrices if isinstance(data.matrices, dict) else {}
    weapon_fatigue = matrices.get("fatigue_factors", {}).get("weapons", {})
    round_map = weapon_fatigue.get(weapon.fatigue_key)
    if not isinstance(round_map, dict) or not round_map:
        return 0

    parsed_rounds = {int(k): abs(int(v)) for k, v in round_map.items()}
    min_round = min(parsed_rounds)
    if melee_round < min_round:
        return 0

    max_round = max(parsed_rounds)
    if melee_round in parsed_rounds:
        raw_penalty = parsed_rounds[melee_round]
    else:
        raw_penalty = parsed_rounds[max_round] + (melee_round - max_round)

    ps_relief = max(0, physical_strength - 15)
    rest_relief = max(0, int(fatigue_relief or 0))
    return max(0, raw_penalty - ps_relief - rest_relief)


def _ps_damage_modifier(ps_score: int) -> int:
    if ps_score > 15:
        return ps_score - 15
    if ps_score < 6:
        return -(6 - ps_score)
    return 0


def _match_weapon_immunity(
    weapon: EquippedWeapon,
    target_immunities: list[str] | None,
) -> str | None:
    if not target_immunities:
        return None
    tags = {str(t).strip().lower() for t in target_immunities if str(t).strip()}
    if not tags:
        return None

    kind = classify_weapon_kind(weapon.name, weapon.id, weapon.damage_dice)
    combined = f"{weapon.name} {weapon.id} {weapon.damage_dice} {weapon.notes}".lower()

    if "laser" in tags and (kind == "laser" or "laser" in combined):
        return "laser"
    if ("heat" in tags or "fire" in tags) and any(
        k in combined for k in ("heat", "flame", "fire", "incendiary", "plasma", "fusion", "blaster")
    ):
        return "heat" if "heat" in tags else "fire"
    if "cold" in tags and any(k in combined for k in ("cold", "cryo", "freeze", "ice")):
        return "cold"
    if "radiation" in tags and any(
        k in combined for k in ("radiation", "fission", "fusion", "atomic", "gamma")
    ):
        return "radiation"
    if ("poison" in tags or "gas" in tags) and any(
        k in combined for k in ("poison", "gas", "toxin", "venom")
    ):
        return "poison" if "poison" in tags else "gas"
    if "sonic" in tags and ("sonic" in combined or kind == "vibro"):
        return "sonic"
    if "energy" in tags and kind in ("laser", "blaster", "stun", "black_ray"):
        return "energy"
    return None


def _match_mental_immunity(
    mutation_name: str,
    target_immunities: list[str] | None,
) -> str | None:
    if not target_immunities:
        return None
    tags = {str(t).strip().lower() for t in target_immunities if str(t).strip()}
    if not tags:
        return None
    lowered = mutation_name.strip().lower()
    if "force field" in lowered:
        return None
    if tags & {"mental", "psionic", "psychic"}:
        return "mental"
    if "cold" in tags and "cryokinesis" in lowered:
        return "cold"
    if ("heat" in tags or "fire" in tags) and "pyrokinesis" in lowered:
        return "heat" if "heat" in tags else "fire"
    return None


def _count_used_power(
    used_powers: list[str] | None,
    canonical_name: str,
    raw_name: str = "",
) -> int:
    if not used_powers:
        return 0
    targets = {canonical_name.strip().lower()}
    if raw_name.strip():
        targets.add(raw_name.strip().lower())
    return sum(1 for entry in used_powers if str(entry or "").strip().lower() in targets)


def _match_physical_power_immunity(
    flavor_kind: str,
    target_immunities: list[str] | None,
) -> str | None:
    if not target_immunities:
        return None
    tags = {str(t).strip().lower() for t in target_immunities if str(t).strip()}
    if not tags:
        return None
    kind = flavor_kind.strip().lower()
    if kind == "heat" and ("heat" in tags or "fire" in tags):
        return "heat" if "heat" in tags else "fire"
    if kind == "radiation" and "radiation" in tags:
        return "radiation"
    if kind == "sonic" and "sonic" in tags:
        return "sonic"
    if kind == "electrical" and ("electrical" in tags or "electricity" in tags or "energy" in tags):
        for tag in ("electrical", "electricity", "energy"):
            if tag in tags:
                return tag
    if kind == "gas" and ("gas" in tags or "poison" in tags):
        return "gas" if "gas" in tags else "poison"
    if kind == "light" and "light" in tags:
        return "light"
    return None


def resolve_player_weapon_attack(
    data: GameData,
    character: CharacterSheet,
    weapon: EquippedWeapon,
    target_ac: int,
    target_hp: int,
    melee_round: int = 1,
    ps_bonus: int = 0,
    dx_bonus: int = 0,
    target_immunities: list[str] | None = None,
    target_name: str = "the target",
    will_force_active: bool = False,
    mental_physical_double: bool = False,
    intuition_active: bool = True,
    target_cn: int = 10,
    fatigue_round: int | None = None,
    fatigue_relief: int = 0,
    target_energy_screen_hp: int = 0,
    check_malfunction: bool = False,
    range_band: str | None = None,
    tactical_hit_bonus: int = 0,
    tactical_damage_bonus: int = 0,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Resolve a player weapon attack using Physical Attack Matrix I, mutations, fatigue, ammo, and immunities."""
    generator = rng if rng is not None else random.Random()
    safe_ac = _clamp(target_ac, 1, 10)
    safe_cn = _clamp(target_cn, 3, 18)
    safe_round = max(1, melee_round)
    safe_screen_hp = max(0, int(target_energy_screen_hp or 0))
    effective_fatigue_round = max(1, int(fatigue_round)) if fatigue_round is not None else safe_round
    range_info = compute_weapon_range_modifiers(weapon, range_band)
    safe_tactical_hit = int(tactical_hit_bonus or 0)
    safe_tactical_dmg = int(tactical_damage_bonus or 0)
    tactical_bonus_applied: dict[str, int] = {
        "hit_bonus": safe_tactical_hit,
        "range_hit_mod": int(range_info["hit_mod"]),
        "damage_bonus": safe_tactical_dmg,
    }
    modifiers = compute_character_combat_modifiers(character)
    artifact_rule = get_artifact_combat_rule(weapon.id) or get_artifact_combat_rule(weapon.name)
    is_stunning_damage = bool(artifact_rule.get("is_stunning_damage", False)) if artifact_rule else False
    condition_label, condition_chance = parse_condition_from_notes(weapon.notes)
    malfunction_roll: int | None = None

    raw_ps = character.attributes.physical_strength + ps_bonus
    raw_dx = character.attributes.dexterity + dx_bonus
    if mental_physical_double:
        effective_ps = _clamp(raw_ps * 2, 1, 36)
        effective_dx = _clamp(raw_dx * 2, 1, 30)
    else:
        effective_ps = _clamp(raw_ps, 1, 30)
        effective_dx = _clamp(raw_dx, 1, 30)

    attacker_name = character.name or "Character"
    applied_modifiers: list[str] = []
    if mental_physical_double:
        applied_modifiers.append("Mental Control over Physical State (2x PS/DX, No Fatigue)")

    if weapon.shots_remaining is not None and weapon.shots_remaining <= 0:
        mechanics_line = f"{weapon.name}: 0 shots/charges remaining."
        log_line = f"{attacker_name} cannot fire {weapon.name}: out of ammo/charges!"
        flavor_line = narrate_player_weapon_attack(
            attacker=attacker_name,
            weapon_name=weapon.name,
            weapon_id=weapon.id,
            damage_dice=weapon.damage_dice,
            target=target_name,
            can_attack=False,
            out_of_ammo=True,
            rng=generator,
        )
        return {
            "weapon_id": weapon.id,
            "weapon_name": weapon.name,
            "weapon_class": weapon.weapon_class,
            "effective_weapon_class": weapon.weapon_class,
            "fatigue_penalty": 0,
            "melee_round": safe_round,
            "can_attack": False,
            "out_of_ammo": True,
            "malfunctioned": False,
            "malfunction_roll": None,
            "condition_label": condition_label,
            "condition_chance": condition_chance,
            "immune": False,
            "immune_tag": None,
            "hit": False,
            "needed_roll": None,
            "raw_roll": None,
            "dx_modifier": character.modifiers.dx_to_hit_mod,
            "modified_roll": None,
            "damage_dice": weapon.damage_dice,
            "damage_rolls": [],
            "ps_damage_mod": 0,
            "damage": 0,
            "screen_absorbed": 0,
            "target_new_energy_screen_hp": safe_screen_hp,
            "previous_target_hp": target_hp,
            "new_target_hp": target_hp,
            "target_defeated": target_hp <= 0,
            "shots_remaining": 0,
            "special_effect": None,
            "instant_kill": False,
            "target_stunned_turns": 0,
            "is_stunning_damage": is_stunning_damage,
            "consumed_will_force": False,
            "applied_modifiers": applied_modifiers,
            "range_band": range_band,
            "range_note": range_info["note"],
            "tactical_bonus_applied": tactical_bonus_applied,
            "flavor_line": flavor_line,
            "mechanics_line": mechanics_line,
            "log_line": log_line,
        }

    if check_malfunction and condition_chance is not None and condition_chance < 100:
        malfunction_roll = roll_dice(1, 100, rng=generator)
        if malfunction_roll > condition_chance:
            mechanics_line = (
                f"Malfunction ({condition_label}, {condition_chance}%): "
                f"{weapon.name} sputters and misfires (d100={malfunction_roll} > {condition_chance}%)."
            )
            log_line = (
                f"{attacker_name}'s {weapon.name} ({condition_label}, {condition_chance}%) "
                f"sputters and malfunctions! (d100={malfunction_roll} > {condition_chance}%)"
            )
            return {
                "weapon_id": weapon.id,
                "weapon_name": weapon.name,
                "weapon_class": weapon.weapon_class,
                "effective_weapon_class": weapon.weapon_class,
                "fatigue_penalty": 0,
                "melee_round": safe_round,
                "can_attack": True,
                "out_of_ammo": False,
                "malfunctioned": True,
                "malfunction_roll": malfunction_roll,
                "condition_label": condition_label,
                "condition_chance": condition_chance,
                "immune": False,
                "immune_tag": None,
                "hit": False,
                "needed_roll": None,
                "raw_roll": None,
                "dx_modifier": character.modifiers.dx_to_hit_mod,
                "modified_roll": None,
                "damage_dice": weapon.damage_dice,
                "damage_rolls": [],
                "ps_damage_mod": 0,
                "damage": 0,
                "screen_absorbed": 0,
                "target_new_energy_screen_hp": safe_screen_hp,
                "previous_target_hp": target_hp,
                "new_target_hp": target_hp,
                "target_defeated": target_hp <= 0,
                "shots_remaining": weapon.shots_remaining,
                "special_effect": None,
                "instant_kill": False,
                "target_stunned_turns": 0,
                "is_stunning_damage": is_stunning_damage,
                "consumed_will_force": False,
                "applied_modifiers": applied_modifiers,
                "range_band": range_band,
                "range_note": range_info["note"],
                "tactical_bonus_applied": tactical_bonus_applied,
                "flavor_line": log_line,
                "mechanics_line": mechanics_line,
                "log_line": log_line,
            }

    fatigue_penalty = compute_weapon_fatigue_penalty(
        data,
        weapon=weapon,
        melee_round=effective_fatigue_round,
        physical_strength=effective_ps,
        fatigue_relief=fatigue_relief,
        ignore_fatigue=mental_physical_double,
    )

    immune_tag = _match_weapon_immunity(weapon, target_immunities)
    if immune_tag is not None:
        shots_remaining = weapon.shots_remaining
        if shots_remaining is not None:
            shots_remaining = max(0, shots_remaining - 1)
        mechanics_line = (
            f"Target immune to {immune_tag}: {weapon.name} deals 0 damage "
            f"(HP {target_hp} -> {target_hp})."
        )
        log_line = f"{attacker_name} attacks with {weapon.name} -> NO EFFECT (target immune to {immune_tag})."
        flavor_line = narrate_player_weapon_attack(
            attacker=attacker_name,
            weapon_name=weapon.name,
            weapon_id=weapon.id,
            damage_dice=weapon.damage_dice,
            target=target_name,
            can_attack=True,
            immune_tag=immune_tag,
            rng=generator,
        )
        return {
            "weapon_id": weapon.id,
            "weapon_name": weapon.name,
            "weapon_class": weapon.weapon_class,
            "effective_weapon_class": max(1, weapon.weapon_class - fatigue_penalty),
            "fatigue_penalty": fatigue_penalty,
            "melee_round": safe_round,
            "can_attack": True,
            "out_of_ammo": False,
            "malfunctioned": False,
            "malfunction_roll": malfunction_roll,
            "condition_label": condition_label,
            "condition_chance": condition_chance,
            "immune": True,
            "immune_tag": immune_tag,
            "hit": False,
            "needed_roll": None,
            "raw_roll": None,
            "dx_modifier": character.modifiers.dx_to_hit_mod,
            "modified_roll": None,
            "damage_dice": weapon.damage_dice,
            "damage_rolls": [],
            "ps_damage_mod": 0,
            "damage": 0,
            "screen_absorbed": 0,
            "target_new_energy_screen_hp": safe_screen_hp,
            "previous_target_hp": target_hp,
            "new_target_hp": target_hp,
            "target_defeated": target_hp <= 0,
            "shots_remaining": shots_remaining,
            "special_effect": None,
            "instant_kill": False,
            "target_stunned_turns": 0,
            "is_stunning_damage": is_stunning_damage,
            "consumed_will_force": False,
            "applied_modifiers": applied_modifiers,
            "range_band": range_band,
            "range_note": range_info["note"],
            "tactical_bonus_applied": tactical_bonus_applied,
            "flavor_line": flavor_line,
            "mechanics_line": mechanics_line,
            "log_line": log_line,
        }

    m1 = resolve_physical_attack_m1(
        data,
        weapon_class=weapon.weapon_class,
        target_ac=safe_ac,
        dx_score=effective_dx,
        fatigue_penalty=fatigue_penalty,
        rng=generator,
    )

    can_attack = bool(m1["can_attack"])
    shots_remaining = weapon.shots_remaining
    if can_attack and shots_remaining is not None:
        shots_remaining = max(0, shots_remaining - 1)

    mut_to_hit = int(modifiers["to_hit_mod"]) + (
        int(modifiers["ranged_to_hit_mod"]) if weapon.is_ranged else 0
    )
    if not intuition_active and modifiers["has_intuition"]:
        mut_to_hit -= 1

    xp_to_hit = int(modifiers.get("xp_to_hit_bonus", 0) or 0)
    range_hit_mod = int(range_info["hit_mod"])
    extra_to_hit = mut_to_hit + xp_to_hit + range_hit_mod + safe_tactical_hit
    if can_attack and mut_to_hit != 0:
        applied_modifiers.append(f"Mutation To-Hit ({mut_to_hit:+d})")
    if can_attack and xp_to_hit != 0:
        applied_modifiers.append(f"XP Veteran To-Hit ({xp_to_hit:+d})")
    if can_attack and range_hit_mod != 0 and range_info["note"]:
        applied_modifiers.append(str(range_info["note"]))
    if can_attack and safe_tactical_hit != 0:
        applied_modifiers.append(f"Tactical To-Hit ({safe_tactical_hit:+d})")

    new_range_band = (
        range_info["closed_to_band"]
        if (can_attack and range_info["closed_to_band"] is not None)
        else range_band
    )

    if can_attack and extra_to_hit != 0:
        effective_to_hit_mod = int(m1["dx_modifier"]) + extra_to_hit
        modified_roll: int | None = int(m1["raw_roll"]) + effective_to_hit_mod
        hit = modified_roll >= int(m1["needed_roll"])
    else:
        effective_to_hit_mod = int(m1["dx_modifier"])
        modified_roll = m1["modified_roll"]
        hit = bool(m1["hit"])

    damage = 0
    damage_rolls: list[int] = []
    ps_damage_mod = 0 if weapon.is_ranged else _ps_damage_modifier(effective_ps)
    special_effect: str | None = None
    instant_kill = False
    target_stunned_turns = 0
    consumed_will_force = False

    if hit:
        base_dice_count = 0
        try:
            rolled = parse_and_roll(weapon.damage_dice, rng=generator)
            damage_rolls = list(rolled.rolls)
            if "d" in str(weapon.damage_dice).lower():
                base_dice_count = len(rolled.rolls)
            damage = max(1, rolled.total + ps_damage_mod)
        except ValueError:
            damage = 0
            special_effect = weapon.damage_dice
            lowered_effect = special_effect.lower()
            if "instant death" in lowered_effect or "disintegration" in lowered_effect:
                instant_kill = True

        total_dice_rolled = base_dice_count

        if damage > 0:
            # Non-powered melee bonus dice (e.g. Heightened Strength +3d6)
            if not weapon.is_ranged and not weapon.is_powered:
                for bonus_expr in modifiers["melee_damage_bonus_dice"]:
                    bonus_roll = parse_and_roll(bonus_expr, rng=generator)
                    damage += bonus_roll.total
                    damage_rolls.extend(bonus_roll.rolls)
                    total_dice_rolled += len(bonus_roll.rolls)
                    applied_modifiers.append(f"Melee Bonus ({bonus_expr}: +{bonus_roll.total})")

            # General weapon bonus dice (e.g. Heightened Precision +2d6, Molecular Understanding +1d6)
            for bonus_expr in modifiers["weapon_damage_bonus_dice"]:
                bonus_roll = parse_and_roll(bonus_expr, rng=generator)
                damage += bonus_roll.total
                damage_rolls.extend(bonus_roll.rolls)
                total_dice_rolled += len(bonus_roll.rolls)
                applied_modifiers.append(f"Weapon Bonus ({bonus_expr}: +{bonus_roll.total})")

            # Flat melee damage modifiers (e.g. Taller +2, Shorter -1, Weight Decrease -1)
            if not weapon.is_ranged and int(modifiers["melee_damage_flat"]) != 0:
                flat_mod = int(modifiers["melee_damage_flat"])
                damage = max(1, damage + flat_mod)
                applied_modifiers.append(f"Melee Flat ({flat_mod:+d})")

            # Intuition +3 per die bonus
            per_die = (
                int(modifiers["damage_per_die_bonus"])
                if (intuition_active and modifiers["has_intuition"])
                else 0
            )
            if per_die > 0 and total_dice_rolled > 0:
                per_die_total = per_die * total_dice_rolled
                damage += per_die_total
                applied_modifiers.append(f"Intuition (+{per_die}/die = +{per_die_total})")

            # 1978 Experience Bonus Matrix: +N damage per die with non-energy weapons
            xp_non_energy_per_die = int(modifiers.get("xp_non_energy_dmg_per_die", 0) or 0)
            if not weapon.is_powered and xp_non_energy_per_die > 0 and total_dice_rolled > 0:
                xp_per_die_total = xp_non_energy_per_die * total_dice_rolled
                damage += xp_per_die_total
                applied_modifiers.append(
                    f"XP Veteran Non-Energy (+{xp_non_energy_per_die}/die = +{xp_per_die_total})"
                )

        # Artifact-specific hit riders (Stun Ray/Rifle/Whip, Needler poison, Fusion Rifle radiation, Black Ray)
        if artifact_rule is not None:
            if artifact_rule.get("instant_kill"):
                instant_kill = True
            rule_stun = int(artifact_rule.get("stun_turns", 0))
            if rule_stun > 0:
                target_stunned_turns = rule_stun
                applied_modifiers.append(f"Stuns target {rule_stun} turn(s)")
            if artifact_rule.get("poison_intensity") is not None or artifact_rule.get("poison_random"):
                p_int = (
                    int(artifact_rule["poison_intensity"])
                    if artifact_rule.get("poison_intensity") is not None
                    else roll_dice(3, 6, rng=generator)
                )
                p_res = resolve_poison(data, intensity=p_int, constitution=safe_cn, rng=generator)
                if p_res.get("is_death"):
                    instant_kill = True
                    special_effect = f"Poison (Int {p_int} vs CN {safe_cn}): LETHAL"
                    applied_modifiers.append(f"Needler Poison Int {p_int} (Lethal)")
                elif p_res.get("damage_total"):
                    p_dmg = int(p_res["damage_total"])
                    damage += p_dmg
                    damage_rolls.extend(p_res.get("damage_rolls", []))
                    applied_modifiers.append(f"Poison Int {p_int} (+{p_dmg} dmg)")
                else:
                    applied_modifiers.append(f"Poison Int {p_int} (Resisted)")
            if artifact_rule.get("radiation_intensity") is not None:
                r_int = int(artifact_rule["radiation_intensity"])
                beams = max(1, int(artifact_rule.get("radiation_beams", 1)))
                beam_notes: list[str] = []
                for beam_idx in range(1, beams + 1):
                    r_res = resolve_radiation(
                        data,
                        intensity=r_int,
                        constitution=safe_cn,
                        roll_mutation_on_m=False,
                        rng=generator,
                    )
                    if r_res.get("is_death"):
                        instant_kill = True
                        beam_notes.append(f"Beam {beam_idx}: LETHAL")
                    elif r_res.get("damage_total"):
                        r_dmg = int(r_res["damage_total"])
                        damage += r_dmg
                        damage_rolls.extend(r_res.get("damage_rolls", []))
                        beam_notes.append(f"Beam {beam_idx}: {r_dmg} dmg")
                    else:
                        beam_notes.append(f"Beam {beam_idx}: {r_res.get('label', 'No Effect')}")
                if beam_notes:
                    summary_beams = ", ".join(beam_notes)
                    applied_modifiers.append(f"Radiation Int {r_int} ({summary_beams})")
                    if not special_effect:
                        special_effect = f"Radiation Int {r_int}: {summary_beams}"

        # Tactical maneuver damage bonus (e.g. Advance / Charge +2 melee damage)
        if safe_tactical_dmg != 0 and damage > 0:
            damage = max(1, damage + safe_tactical_dmg)
            applied_modifiers.append(f"Tactical Damage ({safe_tactical_dmg:+d})")

        # Will Force doubles total rolled damage on hit
        if will_force_active and damage > 0:
            damage *= 2
            consumed_will_force = True
            applied_modifiers.append("Will Force (2x damage)")

    screen_absorbed = 0
    target_new_energy_screen_hp = safe_screen_hp
    if hit:
        screen_absorbed, target_new_energy_screen_hp, new_target_hp, target_defeated = _apply_energy_screen(
            damage,
            target_hp,
            safe_screen_hp,
            instant_kill=instant_kill,
        )
        if screen_absorbed > 0:
            applied_modifiers.append(
                f"Energy Screen absorbed {screen_absorbed} ({target_new_energy_screen_hp} screen HP left)"
            )
        elif instant_kill and safe_screen_hp > 0:
            applied_modifiers.append(
                f"Blocked by Energy Screen ({target_new_energy_screen_hp} screen HP left)"
            )
    else:
        new_target_hp = target_hp
        target_defeated = target_hp <= 0

    if not can_attack:
        mechanics_line = f"Round {safe_round}, Fatigue -{fatigue_penalty}: unable to strike with {weapon.name}."
        log_line = (
            f"{attacker_name} is too fatigued to strike with {weapon.name} "
            f"(Round {safe_round}, Fatigue -{fatigue_penalty})."
        )
    elif hit:
        roll_summary = (
            f"WC {m1['effective_weapon_class']} vs AC {safe_ac}: "
            f"rolled {m1['raw_roll']}{effective_to_hit_mod:+d}={modified_roll} vs {m1['needed_roll']}+"
        )
        mods_note = f" [{', '.join(applied_modifiers)}]" if applied_modifiers else ""
        if instant_kill and target_defeated and special_effect:
            mechanics_line = f"{roll_summary} -> {special_effect} (HP {target_hp} -> 0){mods_note}"
            log_line = (
                f"{attacker_name} HITS with {weapon.name} ({roll_summary}) "
                f"-> {special_effect}! Target defeated (HP {target_hp} -> 0; unshielded living targets only)."
            )
        elif special_effect and damage <= 0:
            mechanics_line = f"{roll_summary} -> Special: {special_effect}{mods_note}"
            log_line = (
                f"{attacker_name} HITS with {weapon.name} ({roll_summary}) "
                f"-> Special effect: {special_effect}.{mods_note}"
            )
        else:
            ps_part = f" {ps_damage_mod:+d} PS" if ps_damage_mod else ""
            mechanics_line = (
                f"{roll_summary} -> {damage} dmg ({weapon.damage_dice}{ps_part}; "
                f"HP {target_hp} -> {new_target_hp}){mods_note}"
            )
            log_line = (
                f"{attacker_name} HITS with {weapon.name} ({roll_summary}) "
                f"for {damage} damage ({weapon.damage_dice}{ps_part}; HP {target_hp} -> {new_target_hp}).{mods_note}"
            )
    else:
        mechanics_line = (
            f"WC {m1['effective_weapon_class']} vs AC {safe_ac}: "
            f"rolled {m1['raw_roll']}{effective_to_hit_mod:+d}={modified_roll}, "
            f"needed {m1['needed_roll']}+ (MISS)"
        )
        log_line = (
            f"{attacker_name} MISSES with {weapon.name} (WC {m1['effective_weapon_class']} vs AC {safe_ac}: "
            f"rolled {m1['raw_roll']}{effective_to_hit_mod:+d}={modified_roll}, needed {m1['needed_roll']}+)."
        )

    # Consume narration RNG strictly AFTER all mechanical rolls
    flavor_rng = random.Random(generator.getrandbits(32))
    flavor_line = narrate_player_weapon_attack(
        attacker=attacker_name,
        weapon_name=weapon.name,
        weapon_id=weapon.id,
        damage_dice=weapon.damage_dice,
        target=target_name,
        hit=hit,
        damage=damage,
        target_defeated=target_defeated,
        instant_kill=instant_kill and target_defeated,
        special_effect=special_effect,
        can_attack=can_attack,
        out_of_ammo=False,
        rng=flavor_rng,
    )

    return {
        "weapon_id": weapon.id,
        "weapon_name": weapon.name,
        "weapon_class": weapon.weapon_class,
        "effective_weapon_class": m1["effective_weapon_class"],
        "fatigue_penalty": fatigue_penalty,
        "melee_round": safe_round,
        "can_attack": can_attack,
        "out_of_ammo": False,
        "malfunctioned": False,
        "malfunction_roll": malfunction_roll,
        "condition_label": condition_label,
        "condition_chance": condition_chance,
        "immune": False,
        "immune_tag": None,
        "hit": hit,
        "needed_roll": m1["needed_roll"],
        "raw_roll": m1["raw_roll"],
        "dx_modifier": m1["dx_modifier"],
        "modified_roll": modified_roll,
        "damage_dice": weapon.damage_dice,
        "damage_rolls": damage_rolls,
        "ps_damage_mod": ps_damage_mod,
        "damage": damage,
        "screen_absorbed": screen_absorbed,
        "target_new_energy_screen_hp": target_new_energy_screen_hp,
        "previous_target_hp": target_hp,
        "new_target_hp": new_target_hp,
        "target_defeated": target_defeated,
        "shots_remaining": shots_remaining,
        "special_effect": special_effect,
        "instant_kill": instant_kill,
        "target_stunned_turns": target_stunned_turns,
        "is_stunning_damage": is_stunning_damage,
        "consumed_will_force": consumed_will_force,
        "applied_modifiers": applied_modifiers,
        "range_band": new_range_band,
        "range_note": range_info["note"],
        "tactical_bonus_applied": tactical_bonus_applied,
        "flavor_line": flavor_line,
        "mechanics_line": mechanics_line,
        "log_line": log_line,
    }


def resolve_player_physical_power(
    data: GameData,
    character: CharacterSheet,
    mutation_name: str,
    target_ac: int = 10,
    target_hp: int = 10,
    target_cn: int = 10,
    target_name: str = "the target",
    target_immunities: list[str] | None = None,
    living_monsters: list[dict[str, Any]] | None = None,
    melee_round: int = 1,
    used_powers: list[str] | None = None,
    target_energy_screen_hp: int = 0,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Resolve an active 1978 Gamma World physical mutation power (attack or buff)."""
    generator = rng if rng is not None else random.Random()
    rule = get_physical_mutation_rule(mutation_name)
    canonical_name = str(rule["name"])
    kind = str(rule["kind"])
    uses_limit = rule.get("uses_per_encounter")
    attacker_name = character.name or "Character"
    safe_ac = _clamp(target_ac, 1, 10)
    safe_cn = _clamp(target_cn, 3, 18)
    safe_screen_hp = max(0, int(target_energy_screen_hp or 0))

    def _base_response(**overrides: Any) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "mutation_name": mutation_name,
            "canonical_name": canonical_name,
            "kind": kind,
            "blocked_reason": None,
            "hit": False,
            "damage": 0,
            "screen_absorbed": 0,
            "target_new_energy_screen_hp": safe_screen_hp,
            "target_new_hp": target_hp,
            "target_defeated": target_hp <= 0,
            "target_stunned_turns": 0,
            "target_tear_gas_turns": 0,
            "evasion_turns_gained": 0,
            "evasion_penalty": 0,
            "ac_buff_bonus": 0,
            "ac_buff_turns": 0,
            "affected_monsters": [],
            "uses_per_encounter": uses_limit,
            "power_marked_used": False,
            "rolls": [],
            "log": "",
            "summary": "",
            "flavor_line": "",
            "mechanics_line": "",
            "log_line": "",
        }
        payload.update(overrides)
        if not payload["log_line"]:
            payload["log_line"] = payload["log"]
        if not payload["summary"]:
            payload["summary"] = payload["log"]
        if not payload["mechanics_line"]:
            payload["mechanics_line"] = payload["log"]
        return payload

    # Reject non_combat, passive, or defect physical mutations
    if kind not in ("active_attack", "active_buff"):
        reason = f"{canonical_name} is a {kind.replace('_', ' ')} mutation and cannot be activated as a combat power."
        return _base_response(
            blocked_reason=reason,
            hit=False,
            log=reason,
            summary=reason,
            flavor_line=reason,
            mechanics_line=reason,
        )

    # Enforce uses_per_encounter limit
    used_count = _count_used_power(used_powers, canonical_name, mutation_name)
    if uses_limit is not None and used_count >= int(uses_limit):
        reason = f"{canonical_name} has already been used ({used_count}/{uses_limit}) this encounter."
        flavor_line = narrate_physical_mutation_power(
            attacker=attacker_name,
            mutation_name=canonical_name,
            power_kind=rule["flavor_kind"],
            target=target_name,
            hit=False,
            on_cooldown=True,
            rng=generator,
        )
        return _base_response(
            blocked_reason=reason,
            hit=False,
            log=reason,
            summary=reason,
            flavor_line=flavor_line,
            mechanics_line=reason,
        )

    # Active Buff powers (Chameleon Powers, Density Control)
    if kind == "active_buff":
        evasion_pen = max(0, int(rule.get("evasion_penalty_to_enemies", 0)))
        evasion_turns = 3 if evasion_pen > 0 else 0
        raw_ac_bonus = abs(int(rule.get("ac_bonus", 0)))
        if raw_ac_bonus == 0 and "density" in canonical_name.lower():
            raw_ac_bonus = 2
        ac_buff_turns = 3 if raw_ac_bonus > 0 else 0
        marked_used = uses_limit is not None

        buff_parts: list[str] = []
        if evasion_pen > 0:
            buff_parts.append(f"-{evasion_pen} to enemy attacks for {evasion_turns} turns")
        if raw_ac_bonus > 0:
            buff_parts.append(f"AC improved by {raw_ac_bonus} for {ac_buff_turns} turns")
        buff_summary = ", ".join(buff_parts) or rule["summary"]
        mechanics_line = f"{canonical_name} activated: {buff_summary}."
        log_line = f"{attacker_name} activates {canonical_name} -> {buff_summary}."

        flavor_rng = random.Random(generator.getrandbits(32))
        flavor_line = narrate_physical_mutation_power(
            attacker=attacker_name,
            mutation_name=canonical_name,
            power_kind=rule["flavor_kind"],
            target=target_name,
            hit=True,
            rng=flavor_rng,
        )
        return _base_response(
            hit=True,
            evasion_turns_gained=evasion_turns,
            evasion_penalty=evasion_pen,
            ac_buff_bonus=raw_ac_bonus,
            ac_buff_turns=ac_buff_turns,
            power_marked_used=marked_used,
            log=log_line,
            summary=mechanics_line,
            flavor_line=flavor_line,
            mechanics_line=mechanics_line,
        )

    # Active Attack powers
    immune_tag = _match_physical_power_immunity(str(rule["flavor_kind"]), target_immunities)
    if immune_tag is not None:
        mechanics_line = f"Target immune to {immune_tag}: {canonical_name} deals 0 damage."
        log_line = f"{attacker_name} uses {canonical_name} -> NO EFFECT (target immune to {immune_tag})."
        flavor_line = narrate_physical_mutation_power(
            attacker=attacker_name,
            mutation_name=canonical_name,
            power_kind=rule["flavor_kind"],
            target=target_name,
            hit=False,
            immune_tag=immune_tag,
            rng=generator,
        )
        return _base_response(
            hit=False,
            power_marked_used=uses_limit is not None,
            log=log_line,
            summary=mechanics_line,
            flavor_line=flavor_line,
            mechanics_line=mechanics_line,
        )

    is_auto_hit = bool(
        rule.get("hits_all_enemies")
        or rule.get("attack_type") == "area"
        or rule.get("flavor_kind") in ("gas", "light", "sonic")
    )
    rolls: list[int] = []
    attack_desc = "Auto-Hit (AoE/Cloud)"
    if is_auto_hit:
        hit = True
    else:
        modifiers = compute_character_combat_modifiers(character)
        wc = 4 if rule.get("attack_type") == "melee" else 10
        m1 = resolve_physical_attack_m1(
            data,
            weapon_class=wc,
            target_ac=safe_ac,
            dx_score=_clamp(character.attributes.dexterity, 1, 30),
            fatigue_penalty=0,
            rng=generator,
        )
        mut_hit_mod = int(modifiers["to_hit_mod"]) + (
            int(modifiers["ranged_to_hit_mod"]) if rule.get("attack_type") == "ranged" else 0
        )
        total_mod = int(m1["dx_modifier"]) + mut_hit_mod
        mod_roll = int(m1["raw_roll"]) + total_mod
        hit = mod_roll >= int(m1["needed_roll"])
        rolls.append(int(m1["raw_roll"]))
        attack_desc = (
            f"WC {wc} vs AC {safe_ac}: rolled {m1['raw_roll']}{total_mod:+d}={mod_roll} vs {m1['needed_roll']}+"
        )

    damage = 0
    screen_absorbed = 0
    target_new_energy_screen_hp = safe_screen_hp
    new_target_hp = target_hp
    target_defeated = target_hp <= 0
    stun_turns = 0
    tg_turns = 0
    affected_monsters: list[dict[str, Any]] = []
    extra_notes: list[str] = []

    if hit:
        stun_turns = int(rule.get("stuns_target_turns", 0))
        tg_turns = int(rule.get("tear_gas_turns", 0))
        if rule.get("hits_all_enemies") and living_monsters:
            active = [
                m
                for m in living_monsters
                if m.get("alive", True) and int(m.get("current_hp", m.get("hp", m.get("max_hp", 1)))) > 0
            ]
            total_aoe_dmg = 0
            total_aoe_screen_abs = 0
            for idx, m in enumerate(active, start=1):
                m_idx = int(m.get("index", idx))
                m_hp = int(m.get("current_hp", m.get("hp", m.get("max_hp", 10))))
                m_screen = max(0, int(m.get("energy_screen_hp", 0) or 0))
                m_dmg = 0
                if rule.get("damage_dice"):
                    d_roll = parse_and_roll(str(rule["damage_dice"]), rng=generator)
                    m_dmg = max(1, d_roll.total)
                    rolls.extend(d_roll.rolls)
                m_scr_abs, m_new_scr, m_new_hp, m_defeated = _apply_energy_screen(m_dmg, m_hp, m_screen)
                total_aoe_dmg += m_dmg
                total_aoe_screen_abs += m_scr_abs
                affected_monsters.append(
                    {
                        "index": m_idx,
                        "new_hp": m_new_hp,
                        "damage": m_dmg,
                        "screen_absorbed": m_scr_abs,
                        "new_energy_screen_hp": m_new_scr,
                        "defeated": m_defeated,
                        "stunned_turns": stun_turns,
                        "tear_gas_turns": tg_turns,
                    }
                )
            damage = total_aoe_dmg
            screen_absorbed = total_aoe_screen_abs
            if affected_monsters:
                new_target_hp = affected_monsters[0]["new_hp"]
                target_new_energy_screen_hp = affected_monsters[0]["new_energy_screen_hp"]
                target_defeated = all(a["defeated"] for a in affected_monsters)
            extra_notes.append(f"hit {len(affected_monsters)} foe(s) for {damage} total dmg")
            if screen_absorbed > 0:
                extra_notes.append(f"Energy Screen absorbed {screen_absorbed}")
        else:
            rad_lethal = False
            if rule.get("damage_dice"):
                d_roll = parse_and_roll(str(rule["damage_dice"]), rng=generator)
                damage = max(1, d_roll.total)
                rolls.extend(d_roll.rolls)
            if rule.get("radiation_intensity") is not None or rule.get("radiation_random"):
                r_int = (
                    roll_dice(3, 6, rng=generator)
                    if rule.get("radiation_random")
                    else int(rule["radiation_intensity"])
                )
                rad_res = resolve_radiation(
                    data,
                    intensity=r_int,
                    constitution=safe_cn,
                    roll_mutation_on_m=False,
                    rng=generator,
                )
                if rad_res.get("is_death"):
                    damage = target_hp
                    rad_lethal = True
                    extra_notes.append(f"Radiation Int {r_int}: LETHAL")
                elif rad_res.get("damage_total"):
                    r_dmg = int(rad_res["damage_total"])
                    damage += r_dmg
                    rolls.extend(rad_res.get("damage_rolls", []))
                    extra_notes.append(f"Radiation Int {r_int}: {r_dmg} dmg")
                else:
                    extra_notes.append(f"Radiation Int {r_int}: {rad_res.get('label', 'No Effect')}")
            screen_absorbed, target_new_energy_screen_hp, new_target_hp, target_defeated = _apply_energy_screen(
                damage,
                target_hp,
                safe_screen_hp,
                instant_kill=rad_lethal,
            )
            if screen_absorbed > 0:
                extra_notes.append(
                    f"Energy Screen absorbed {screen_absorbed} ({target_new_energy_screen_hp} screen HP left)"
                )

        if stun_turns > 0:
            extra_notes.append(f"stunned {stun_turns} turn(s)")
        if tg_turns > 0:
            extra_notes.append(f"tear gas -2 aim ({tg_turns} turns)")

        detail_str = ", ".join(extra_notes)
        if damage > 0:
            mechanics_line = (
                f"{canonical_name} ({attack_desc}) -> {damage} dmg "
                f"(HP {target_hp} -> {new_target_hp})"
                + (f" [{detail_str}]" if detail_str else "")
            )
            log_line = (
                f"{attacker_name} uses {canonical_name} ({attack_desc}) -> HIT for {damage} damage"
                + (f" ({detail_str})" if detail_str else "")
                + "."
            )
        else:
            mechanics_line = f"{canonical_name} ({attack_desc}) -> HIT ({detail_str or rule['summary']})"
            log_line = f"{attacker_name} uses {canonical_name} ({attack_desc}) -> {detail_str or rule['summary']}."
    else:
        mechanics_line = f"{canonical_name} ({attack_desc}) -> MISS"
        log_line = f"{attacker_name} misses with {canonical_name} ({attack_desc})."

    flavor_rng = random.Random(generator.getrandbits(32))
    flavor_line = narrate_physical_mutation_power(
        attacker=attacker_name,
        mutation_name=canonical_name,
        power_kind=rule["flavor_kind"],
        target=target_name,
        hit=hit,
        damage=damage,
        target_defeated=target_defeated,
        rng=flavor_rng,
    )

    return _base_response(
        hit=hit,
        damage=damage,
        screen_absorbed=screen_absorbed,
        target_new_energy_screen_hp=target_new_energy_screen_hp,
        target_new_hp=new_target_hp,
        target_defeated=target_defeated,
        target_stunned_turns=stun_turns,
        target_tear_gas_turns=tg_turns,
        affected_monsters=affected_monsters,
        power_marked_used=uses_limit is not None,
        rolls=rolls,
        log=log_line,
        summary=mechanics_line,
        flavor_line=flavor_line,
        mechanics_line=mechanics_line,
    )


def resolve_player_mental_attack(
    data: GameData,
    character: CharacterSheet,
    mutation_name: str,
    target_ms: int,
    target_hp: int,
    melee_round: int = 1,
    last_mental_blast_round: int | None = None,
    target_immunities: list[str] | None = None,
    target_name: str = "the target",
    used_powers: list[str] | None = None,
    concentration_streak: int = 1,
    living_monsters: list[dict[str, Any]] | None = None,
    ms_bonus: int = 0,
    character_hp: int | None = None,
    character_max_hp: int | None = None,
    target_energy_screen_hp: int = 0,
    tactical_hit_bonus: int = 0,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Resolve a player psionic power on the 1978 Mental Attack Matrix with full 1E catalog rules."""
    generator = rng if rng is not None else random.Random()
    safe_tactical_hit = int(tactical_hit_bonus or 0)
    modifiers = compute_character_combat_modifiers(character)
    rule = get_mental_mutation_rule(mutation_name)
    canonical_name = str(rule["name"])
    kind = str(rule["kind"])
    uses_limit = rule.get("uses_per_encounter")

    attacker_ms = _clamp(int(modifiers["effective_ms"]) + int(ms_bonus), 3, 18)
    defender_ms = _clamp(target_ms, 3, 18)
    safe_round = max(1, melee_round)
    safe_screen_hp = max(0, int(target_energy_screen_hp or 0))
    lowered = canonical_name.strip().lower()
    attacker_name = character.name or "Character"
    current_hp = int(character_hp) if character_hp is not None else int(character.current_hp)
    max_hp = int(character_max_hp) if character_max_hp is not None else int(character.max_hp)

    def _mental_response(**overrides: Any) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "mutation_name": mutation_name,
            "canonical_name": canonical_name,
            "is_damaging": False,
            "can_attack": True,
            "on_cooldown": False,
            "cooldown_blocked": False,
            "cooldown_turns": 0,
            "mental_blast_used": False,
            "immune": False,
            "immune_tag": None,
            "attacker_ms": attacker_ms,
            "defender_ms": defender_ms,
            "needed_roll": None,
            "raw_roll": None,
            "auto_hit": False,
            "no_effect": False,
            "hit": False,
            "damage_rolls": [],
            "damage": 0,
            "screen_absorbed": 0,
            "target_new_energy_screen_hp": safe_screen_hp,
            "previous_target_hp": target_hp,
            "new_target_hp": target_hp,
            "target_new_hp": target_hp,
            "target_defeated": target_hp <= 0,
            "force_field_hp": 0,
            "force_field_hp_gained": 0,
            "blocked_reason": None,
            "backfired": False,
            "self_damage": 0,
            "absorption_hp_gained": 0,
            "leeched_hp": 0,
            "leeched_hp_gained": 0,
            "healed_hp": 0,
            "new_character_hp": None,
            "caster_hp_dropped_to": None,
            "caster_incapacitated_turns": 0,
            "target_stunned_turns": 0,
            "evasion_turns_gained": 0,
            "evasion_penalty": 0,
            "light_wave_activated": False,
            "will_force_activated": False,
            "mental_physical_double_activated": False,
            "next_concentration_streak": None,
            "affected_monsters": [],
            "uses_per_encounter": uses_limit,
            "power_marked_used": False,
            "tactical_hit_bonus": safe_tactical_hit,
            "effect_note": "",
            "flavor_line": "",
            "mechanics_line": "",
            "log_line": "",
            "log": "",
            "summary": "",
        }
        payload.update(overrides)
        # Keep aliases synchronized
        payload["target_new_hp"] = payload["new_target_hp"]
        if payload["force_field_hp_gained"] and not payload["force_field_hp"]:
            payload["force_field_hp"] = payload["force_field_hp_gained"]
        elif payload["force_field_hp"] and not payload["force_field_hp_gained"]:
            payload["force_field_hp_gained"] = payload["force_field_hp"]
        if payload["leeched_hp_gained"] and not payload["leeched_hp"]:
            payload["leeched_hp"] = payload["leeched_hp_gained"]
        elif payload["leeched_hp"] and not payload["leeched_hp_gained"]:
            payload["leeched_hp_gained"] = payload["leeched_hp"]
        if payload["on_cooldown"]:
            payload["cooldown_blocked"] = True
        if not payload["log"]:
            payload["log"] = payload["log_line"]
        if not payload["log_line"]:
            payload["log_line"] = payload["log"]
        if not payload["summary"]:
            payload["summary"] = payload["mechanics_line"] or payload["log"]
        return payload

    # 1. Reject mental defects
    if kind == "defect" or any(k in lowered for k in _DEFECT_MENTAL_KEYWORDS):
        note = f"{mutation_name} is a mental defect and cannot be used as an attack."
        flavor_line = narrate_player_mental_attack(
            attacker=attacker_name,
            mutation_name=mutation_name,
            target=target_name,
            is_defect=True,
            rng=generator,
        )
        return _mental_response(
            can_attack=False,
            no_effect=True,
            blocked_reason=note,
            effect_note=note,
            flavor_line=flavor_line,
            mechanics_line=note,
            log_line=f"{attacker_name} cannot attack with {mutation_name}: {note}",
        )

    # 2. Reject passive and non_combat mutations (Telepathy preserved for legacy utility matrix roll)
    if kind in ("passive", "non_combat") and lowered != "telepathy":
        note = f"{canonical_name} is a {kind.replace('_', ' ')} mental mutation and cannot be activated in combat."
        flavor_line = narrate_player_mental_attack(
            attacker=attacker_name,
            mutation_name=canonical_name,
            target=target_name,
            no_effect=True,
            rng=generator,
        )
        return _mental_response(
            can_attack=False,
            no_effect=True,
            blocked_reason=note,
            effect_note=note,
            flavor_line=flavor_line,
            mechanics_line=note,
            log_line=f"{attacker_name} cannot activate {canonical_name}: {note}",
        )

    # 3. Enforce uses_per_encounter lock
    used_count = _count_used_power(used_powers, canonical_name, mutation_name)
    if uses_limit is not None and used_count >= int(uses_limit):
        note = f"{canonical_name} can only be used {uses_limit}x per encounter (already used)."
        flavor_line = narrate_player_mental_attack(
            attacker=attacker_name,
            mutation_name=canonical_name,
            target=target_name,
            on_cooldown=True,
            rng=generator,
        )
        return _mental_response(
            can_attack=False,
            blocked_reason=note,
            effect_note=note,
            flavor_line=flavor_line,
            mechanics_line=note,
            log_line=f"{attacker_name} cannot use {canonical_name}: {note}",
        )

    # 4. Mental Blast: usable every other melee turn per 1978 1E rules (pp. 12-13)
    if (
        "mental blast" in lowered
        and last_mental_blast_round is not None
        and (safe_round - last_mental_blast_round) < 2
    ):
        note = "Mental Blast may only be used every other melee turn (recharging this round)."
        flavor_line = narrate_player_mental_attack(
            attacker=attacker_name,
            mutation_name=mutation_name,
            target=target_name,
            on_cooldown=True,
            rng=generator,
        )
        return _mental_response(
            is_damaging=True,
            can_attack=False,
            on_cooldown=True,
            cooldown_blocked=True,
            cooldown_turns=1,
            blocked_reason=note,
            effect_note=note,
            flavor_line=flavor_line,
            mechanics_line=note,
            log_line=f"{attacker_name} cannot use {mutation_name} on Round {safe_round}: {note}",
        )

    # 5. Anti-reflection defect: 25% chance any mental power backfires onto caster
    if modifiers["has_anti_reflection"] and generator.random() < 0.25:
        self_dmg = 0
        self_rolls: list[int] = []
        if kind == "active_attack":
            if rule.get("escalating_max_dice"):
                streak = _clamp(int(concentration_streak), 1, int(rule["escalating_max_dice"]))
                self_rolls = roll_individual(streak, 6, rng=generator)
                self_dmg = sum(self_rolls)
            elif rule.get("damage_dice"):
                d_roll = parse_and_roll(str(rule["damage_dice"]), rng=generator)
                self_rolls = list(d_roll.rolls)
                self_dmg = max(1, d_roll.total)
            elif rule.get("flat_damage"):
                self_dmg = int(rule["flat_damage"])
            elif rule.get("drains_to_one_hp"):
                self_dmg = max(0, current_hp - 1)
        note = (
            f"Anti-reflection backfire! {canonical_name} reverses onto {attacker_name}"
            + (f" for {self_dmg} self-damage!" if self_dmg > 0 else " and fizzles harmlessly!")
        )
        flavor_rng = random.Random(generator.getrandbits(32))
        flavor_line = narrate_player_mental_attack(
            attacker=attacker_name,
            mutation_name=canonical_name,
            target=target_name,
            damage=self_dmg,
            backfired=True,
            rng=flavor_rng,
        )
        return _mental_response(
            backfired=True,
            self_damage=self_dmg,
            damage_rolls=self_rolls,
            hit=False,
            effect_note=note,
            flavor_line=flavor_line,
            mechanics_line=note,
            log_line=note,
        )

    # 6. Self-targeted defensive, healing, and buff mental powers (bypass target mental immunity & matrix)
    if lowered == "force field generation" or (
        rule.get("barrier_dice") and not rule.get("stuns_target_turns")
    ):
        barrier_rolls = roll_individual(5, 6, rng=generator)
        barrier_hp = sum(barrier_rolls)
        note = (
            f"Force Field Generation creates a personal energy wall absorbing {barrier_hp} HP "
            f"(5d6: {barrier_rolls}) of physical damage for up to 1 hour (1/encounter; does not damage targets)."
        )
        flavor_rng = random.Random(generator.getrandbits(32))
        flavor_line = narrate_player_mental_attack(
            attacker=attacker_name,
            mutation_name=mutation_name,
            target=target_name,
            hit=True,
            force_field_hp=barrier_hp,
            rng=flavor_rng,
        )
        return _mental_response(
            auto_hit=True,
            hit=True,
            force_field_hp=barrier_hp,
            force_field_hp_gained=barrier_hp,
            power_marked_used=True,
            effect_note=note,
            flavor_line=flavor_line,
            mechanics_line=f"Force Field Barrier: {barrier_hp} HP (5d6: {barrier_rolls})",
            log_line=f"{attacker_name} activates {mutation_name} -> {note}",
        )

    if rule.get("absorption_self_hp"):
        abs_hp = max(1, current_hp)
        note = f"Absorption raises a protective energy buffer of {abs_hp} HP (equal to current HP; 1/encounter)."
        flavor_rng = random.Random(generator.getrandbits(32))
        flavor_line = narrate_player_mental_attack(
            attacker=attacker_name,
            mutation_name=canonical_name,
            target=target_name,
            hit=True,
            rng=flavor_rng,
        )
        return _mental_response(
            auto_hit=True,
            hit=True,
            absorption_hp_gained=abs_hp,
            power_marked_used=True,
            effect_note=note,
            flavor_line=flavor_line,
            mechanics_line=f"Absorption Buffer: +{abs_hp} HP",
            log_line=f"{attacker_name} activates {canonical_name} -> {note}",
        )

    if rule.get("heals_full"):
        new_char_hp = max(current_hp, max_hp)
        healed = max(0, new_char_hp - current_hp)
        note = f"Total Healing restores {healed} HP (HP {current_hp} -> {new_char_hp}; 1/encounter)."
        flavor_rng = random.Random(generator.getrandbits(32))
        flavor_line = narrate_player_mental_attack(
            attacker=attacker_name,
            mutation_name=canonical_name,
            target=target_name,
            hit=True,
            rng=flavor_rng,
        )
        return _mental_response(
            auto_hit=True,
            hit=True,
            healed_hp=healed,
            new_character_hp=new_char_hp,
            power_marked_used=True,
            effect_note=note,
            flavor_line=flavor_line,
            mechanics_line=f"Total Healing: +{healed} HP ({current_hp} -> {new_char_hp})",
            log_line=f"{attacker_name} activates {canonical_name} -> {note}",
        )

    if rule.get("doubles_ps_dx"):
        note = "Mental Control over Physical State activated: PS and DX doubled for combat attacks (1/encounter)."
        flavor_rng = random.Random(generator.getrandbits(32))
        flavor_line = narrate_player_mental_attack(
            attacker=attacker_name,
            mutation_name=canonical_name,
            target=target_name,
            hit=True,
            rng=flavor_rng,
        )
        return _mental_response(
            auto_hit=True,
            hit=True,
            mental_physical_double_activated=True,
            power_marked_used=True,
            effect_note=note,
            flavor_line=flavor_line,
            mechanics_line="Mental Control over Physical State: 2x PS & DX active",
            log_line=f"{attacker_name} activates {canonical_name} -> {note}",
        )

    if rule.get("doubles_next_attack"):
        note = "Will Force primed: next hitting weapon attack deals 2x total damage (1/encounter)."
        flavor_rng = random.Random(generator.getrandbits(32))
        flavor_line = narrate_player_mental_attack(
            attacker=attacker_name,
            mutation_name=canonical_name,
            target=target_name,
            hit=True,
            rng=flavor_rng,
        )
        return _mental_response(
            auto_hit=True,
            hit=True,
            will_force_activated=True,
            power_marked_used=True,
            effect_note=note,
            flavor_line=flavor_line,
            mechanics_line="Will Force: next weapon hit deals 2x damage",
            log_line=f"{attacker_name} activates {canonical_name} -> {note}",
        )

    if rule.get("negates_lasers"):
        ev_pen = int(rule.get("evasion_penalty_to_enemies") or 2)
        note = f"Light Wave Manipulation active: negates laser/light attacks and imposes -{ev_pen} enemy aim for 3 turns."
        flavor_rng = random.Random(generator.getrandbits(32))
        flavor_line = narrate_player_mental_attack(
            attacker=attacker_name,
            mutation_name=canonical_name,
            target=target_name,
            hit=True,
            rng=flavor_rng,
        )
        return _mental_response(
            auto_hit=True,
            hit=True,
            light_wave_activated=True,
            evasion_turns_gained=3,
            evasion_penalty=ev_pen,
            power_marked_used=uses_limit is not None,
            effect_note=note,
            flavor_line=flavor_line,
            mechanics_line=f"Light Wave Manipulation: Laser Immunity + -{ev_pen} enemy aim (3 turns)",
            log_line=f"{attacker_name} activates {canonical_name} -> {note}",
        )

    if lowered == "teleportation":
        ev_pen = int(rule.get("evasion_penalty_to_enemies") or 2)
        note = f"Teleportation blinks clear of danger: -{ev_pen} penalty to enemy attacks for 2 turns."
        flavor_rng = random.Random(generator.getrandbits(32))
        flavor_line = narrate_player_mental_attack(
            attacker=attacker_name,
            mutation_name=canonical_name,
            target=target_name,
            hit=True,
            rng=flavor_rng,
        )
        return _mental_response(
            auto_hit=True,
            hit=True,
            evasion_turns_gained=2,
            evasion_penalty=ev_pen,
            power_marked_used=uses_limit is not None,
            effect_note=note,
            flavor_line=flavor_line,
            mechanics_line=f"Teleportation: -{ev_pen} enemy aim (2 turns)",
            log_line=f"{attacker_name} uses {canonical_name} -> {note}",
        )

    # 7. Target immunity check for offensive mental powers
    immune_tag = _match_mental_immunity(canonical_name, target_immunities)
    if immune_tag is not None:
        note = f"Target is immune to {immune_tag} attacks; {mutation_name} has no effect."
        flavor_line = narrate_player_mental_attack(
            attacker=attacker_name,
            mutation_name=mutation_name,
            target=target_name,
            immune_tag=immune_tag,
            rng=generator,
        )
        return _mental_response(
            immune=True,
            immune_tag=immune_tag,
            no_effect=True,
            effect_note=note,
            flavor_line=flavor_line,
            mechanics_line=f"Target immune to {immune_tag} -> NO EFFECT.",
            log_line=f"{attacker_name} uses {mutation_name} -> NO EFFECT ({note})",
        )

    # 8. Mental Attack Matrix resolution
    result = resolve_mental_attack(
        data,
        attacker_ms=attacker_ms,
        defender_ms=defender_ms,
        rng=generator,
    )
    if (
        safe_tactical_hit != 0
        and not result["auto_hit"]
        and not result["no_effect"]
        and result["raw_roll"] is not None
        and result["needed_roll"] is not None
    ):
        result = {
            **result,
            "hit": (int(result["raw_roll"]) + safe_tactical_hit) >= int(result["needed_roll"]),
        }

    is_damaging = False
    damage_rolls: list[int] = []
    damage = 0
    screen_absorbed = 0
    target_new_energy_screen_hp = safe_screen_hp
    cooldown_turns = 0
    mental_blast_used = "mental blast" in lowered
    power_marked_used = uses_limit is not None
    extra: dict[str, Any] = {}
    effect_note = ""
    new_target_hp = target_hp

    if result["hit"]:
        if "mental blast" in lowered:
            is_damaging = True
            cooldown_turns = 1
            damage_rolls = roll_individual(3, 6, rng=generator)
            damage = sum(damage_rolls)
            screen_absorbed, target_new_energy_screen_hp, new_target_hp, _ = _apply_energy_screen(
                damage, target_hp, safe_screen_hp
            )
            effect_note = (
                f"Inflicts {damage} psychic damage (3d6: {damage_rolls}; range 15m, usable every other melee turn)."
            )
        elif rule.get("drains_to_one_hp"):
            is_damaging = True
            raw_drain = max(0, target_hp - 1)
            damage = raw_drain
            screen_absorbed, target_new_energy_screen_hp, new_target_hp, _ = _apply_energy_screen(
                raw_drain, target_hp, safe_screen_hp
            )
            if safe_screen_hp == 0:
                new_target_hp = min(target_hp, 1)
            affected: list[dict[str, Any]] = []
            if living_monsters:
                total_scr = 0
                for idx, m in enumerate(living_monsters, start=1):
                    if not m.get("alive", True):
                        continue
                    m_hp = int(m.get("current_hp", m.get("hp", m.get("max_hp", 1))))
                    if m_hp <= 0:
                        continue
                    m_screen = max(0, int(m.get("energy_screen_hp", 0) or 0))
                    m_dmg = max(0, m_hp - 1)
                    m_scr_abs, m_new_scr, m_new_hp, _ = _apply_energy_screen(m_dmg, m_hp, m_screen)
                    if m_screen == 0:
                        m_new_hp = min(m_hp, 1)
                    total_scr += m_scr_abs
                    affected.append(
                        {
                            "index": int(m.get("index", idx)),
                            "new_hp": m_new_hp,
                            "damage": m_dmg,
                            "screen_absorbed": m_scr_abs,
                            "new_energy_screen_hp": m_new_scr,
                            "defeated": False,
                            "stunned_turns": 0,
                            "tear_gas_turns": 0,
                        }
                    )
                if affected:
                    screen_absorbed = total_scr
                    target_new_energy_screen_hp = affected[0]["new_energy_screen_hp"]
            incap_turns = roll_dice(1, 20, rng=generator)
            extra["caster_incapacitated_turns"] = incap_turns
            extra["affected_monsters"] = affected
            effect_note = (
                f"Death Field drains all beings within 20m down to 1 HP (-{damage} HP on target). "
                f"Caster is incapacitated for {incap_turns} melee turns (1d20)."
            )
        elif rule.get("leeches_hp"):
            is_damaging = True
            flat_drain = int(rule.get("flat_damage") or 6)
            affected = []
            if living_monsters:
                total_scr = 0
                for idx, m in enumerate(living_monsters, start=1):
                    if not m.get("alive", True):
                        continue
                    m_hp = int(m.get("current_hp", m.get("hp", m.get("max_hp", 1))))
                    if m_hp <= 0:
                        continue
                    m_screen = max(0, int(m.get("energy_screen_hp", 0) or 0))
                    m_scr_abs, m_new_scr, m_new_hp, m_def = _apply_energy_screen(flat_drain, m_hp, m_screen)
                    drained = max(0, m_hp - m_new_hp)
                    total_scr += m_scr_abs
                    affected.append(
                        {
                            "index": int(m.get("index", idx)),
                            "new_hp": m_new_hp,
                            "damage": drained if m_screen > 0 else min(m_hp, flat_drain),
                            "screen_absorbed": m_scr_abs,
                            "new_energy_screen_hp": m_new_scr,
                            "defeated": m_def,
                            "stunned_turns": 0,
                            "tear_gas_turns": 0,
                        }
                    )
                total_leeched = sum(a["damage"] for a in affected)
                damage = flat_drain
                screen_absorbed = total_scr
                if affected:
                    new_target_hp = affected[0]["new_hp"]
                    target_new_energy_screen_hp = affected[0]["new_energy_screen_hp"]
                else:
                    screen_absorbed, target_new_energy_screen_hp, new_target_hp, _ = _apply_energy_screen(
                        flat_drain, target_hp, safe_screen_hp
                    )
            else:
                damage = flat_drain
                screen_absorbed, target_new_energy_screen_hp, new_target_hp, _ = _apply_energy_screen(
                    flat_drain, target_hp, safe_screen_hp
                )
                total_leeched = max(0, target_hp - new_target_hp) if safe_screen_hp > 0 else flat_drain
            extra["leeched_hp"] = total_leeched
            extra["leeched_hp_gained"] = total_leeched
            extra["affected_monsters"] = affected
            effect_note = (
                f"Life Leech drains {flat_drain} HP from each intelligent foe in range "
                f"and adds {total_leeched} temporary leeched HP to the mutant."
            )
        elif rule.get("escalating_max_dice"):
            is_damaging = True
            max_dice = int(rule["escalating_max_dice"])
            streak = _clamp(int(concentration_streak), 1, max_dice)
            damage_rolls = roll_individual(streak, 6, rng=generator)
            damage = sum(damage_rolls)
            screen_absorbed, target_new_energy_screen_hp, new_target_hp, _ = _apply_energy_screen(
                damage, target_hp, safe_screen_hp
            )
            next_streak = min(max_dice, streak + 1)
            extra["next_concentration_streak"] = next_streak
            effect_note = (
                f"Inflicts {damage} damage on concentration turn {streak} "
                f"({streak}d6: {damage_rolls}; escalates to {next_streak}d6 next turn)."
            )
        elif rule.get("molecular_disruption"):
            kill_pct = min(90, attacker_ms * 5)
            d100_roll = roll_dice(1, 100, rng=generator)
            disrupted = d100_roll <= kill_pct
            extra["disruption_roll"] = d100_roll
            extra["disruption_target_pct"] = kill_pct
            extra["disruption_succeeded"] = disrupted
            extra["caster_hp_dropped_to"] = 1
            if disrupted:
                is_damaging = True
                damage = target_hp
                screen_absorbed, target_new_energy_screen_hp, new_target_hp, _ = _apply_energy_screen(
                    damage, target_hp, safe_screen_hp, instant_kill=True
                )
            effect_note = (
                f"Molecular Disruption (5%/MS = {kill_pct}%, rolled {d100_roll}): "
                f"{'SUCCEEDS (target disintegrated!)' if disrupted else 'FAILS'}. "
                f"Caster is reduced to 1 HP."
            )
        elif rule.get("stuns_target_turns") or rule.get("barrier_dice"):
            stun_t = int(rule.get("stuns_target_turns", 0))
            ev_pen = int(rule.get("evasion_penalty_to_enemies", 0))
            ev_turns = 3 if ev_pen > 0 else 0
            if stun_t > 0:
                extra["target_stunned_turns"] = stun_t
            if ev_pen > 0:
                extra["evasion_penalty"] = ev_pen
                extra["evasion_turns_gained"] = ev_turns
            if rule.get("barrier_dice"):
                b_roll = parse_and_roll(str(rule["barrier_dice"]), rng=generator)
                extra["force_field_hp"] = b_roll.total
                extra["force_field_hp_gained"] = b_roll.total
            parts: list[str] = []
            if stun_t > 0:
                parts.append(f"stuns target for {stun_t} turn(s)")
            if ev_pen > 0:
                parts.append(f"-{ev_pen} enemy aim ({ev_turns} turns)")
            if extra.get("force_field_hp_gained"):
                parts.append(f"+{extra['force_field_hp_gained']} HP barrier")
            effect_note = f"{canonical_name} takes hold: {', '.join(parts)}."
        elif rule.get("damage_dice"):
            is_damaging = True
            d_roll = parse_and_roll(str(rule["damage_dice"]), rng=generator)
            damage_rolls = list(d_roll.rolls)
            damage = max(1, d_roll.total)
            screen_absorbed, target_new_energy_screen_hp, new_target_hp, _ = _apply_energy_screen(
                damage, target_hp, safe_screen_hp
            )
            effect_note = f"{canonical_name} inflicts {damage} damage ({rule['damage_dice']}: {damage_rolls})."
        else:
            is_damaging = False
            effect_note = f"{mutation_name} takes effect on target (non-damaging utility mutation)."
        if screen_absorbed > 0:
            effect_note = (
                f"{effect_note} Energy Screen absorbed {screen_absorbed} "
                f"({target_new_energy_screen_hp} screen HP left)."
            )
    elif result["no_effect"]:
        effect_note = "Target Mental Strength is too high; no effect (NE)."
    else:
        effect_note = "Target resists the mental assault."

    target_defeated = new_target_hp <= 0

    if result["auto_hit"]:
        roll_desc = "Auto-Hit (A)"
    elif result["no_effect"]:
        roll_desc = "No Effect (NE)"
    elif safe_tactical_hit != 0 and result["raw_roll"] is not None:
        roll_desc = (
            f"rolled {result['raw_roll']}{safe_tactical_hit:+d}="
            f"{int(result['raw_roll']) + safe_tactical_hit} vs {result['needed_roll']}+"
        )
    else:
        roll_desc = f"rolled {result['raw_roll']} vs {result['needed_roll']}+"

    if result["hit"] and is_damaging:
        mechanics_line = (
            f"MS {attacker_ms} vs MS {defender_ms}: {roll_desc} -> "
            f"{damage} dmg (HP {target_hp} -> {new_target_hp})"
        )
        log_line = (
            f"{attacker_name} uses {mutation_name} (MS {attacker_ms} vs MS {defender_ms}: {roll_desc}) "
            f"-> HIT for {damage} damage (HP {target_hp} -> {new_target_hp}). {effect_note}"
        )
    elif result["hit"]:
        mechanics_line = f"MS {attacker_ms} vs MS {defender_ms}: {roll_desc} -> {effect_note}"
        log_line = (
            f"{attacker_name} uses {mutation_name} (MS {attacker_ms} vs MS {defender_ms}: {roll_desc}) "
            f"-> {effect_note}"
        )
    else:
        mechanics_line = f"MS {attacker_ms} vs MS {defender_ms}: {roll_desc} -> MISS"
        log_line = (
            f"{attacker_name} uses {mutation_name} (MS {attacker_ms} vs MS {defender_ms}: {roll_desc}) "
            f"-> MISS. {effect_note}"
        )

    flavor_rng = random.Random(generator.getrandbits(32))
    flavor_line = narrate_player_mental_attack(
        attacker=attacker_name,
        mutation_name=mutation_name,
        target=target_name,
        hit=bool(result["hit"]),
        damage=damage,
        target_defeated=target_defeated,
        no_effect=bool(result["no_effect"]),
        rng=flavor_rng,
    )

    return _mental_response(
        is_damaging=is_damaging,
        can_attack=True,
        on_cooldown=False,
        cooldown_turns=cooldown_turns,
        mental_blast_used=mental_blast_used,
        needed_roll=result["needed_roll"],
        raw_roll=result["raw_roll"],
        auto_hit=result["auto_hit"],
        no_effect=result["no_effect"],
        hit=result["hit"],
        damage_rolls=damage_rolls,
        damage=damage,
        screen_absorbed=screen_absorbed,
        target_new_energy_screen_hp=target_new_energy_screen_hp,
        new_target_hp=new_target_hp,
        target_defeated=target_defeated,
        power_marked_used=power_marked_used,
        effect_note=effect_note,
        flavor_line=flavor_line,
        mechanics_line=mechanics_line,
        log_line=log_line,
        **extra,
    )


def _estimate_dice_avg(expr: str) -> float:
    """Estimate average damage of a simple dice expression like '2d6+1' or '1d8'."""
    match = re.match(r"^\s*(\d+)d(\d+)(?:\s*([+-])\s*(\d+))?\s*$", str(expr or ""), re.IGNORECASE)
    if not match:
        return 3.5
    count = int(match.group(1))
    sides = int(match.group(2))
    bonus = int(match.group(4) or 0)
    if match.group(3) == "-":
        bonus = -bonus
    return count * (sides + 1) / 2.0 + bonus


def _match_companion_attack_immunity(
    attack: dict[str, Any],
    target_immunities: list[str] | None,
) -> str | None:
    if not target_immunities:
        return None
    tags = {str(t).strip().lower() for t in target_immunities if str(t).strip()}
    if not tags:
        return None
    name_l = str(attack.get("name") or "").lower()
    kind_l = str(attack.get("flavor_kind") or "").lower()
    combined = f"{name_l} {kind_l}"
    if "laser" in tags and (kind_l == "laser" or "laser" in name_l):
        return "laser"
    if ("heat" in tags or "fire" in tags) and any(
        tok in combined for tok in ("flame", "fire", "heat", "torch", "incinerator", "blaster", "plasma")
    ):
        return "heat" if "heat" in tags else "fire"
    if "sonic" in tags and ("sonic" in combined or kind_l == "vibro" or "vibro" in name_l):
        return "sonic"
    if ("electrical" in tags or "electricity" in tags) and any(
        tok in combined for tok in ("electric", "stun", "paralysis")
    ):
        return "electrical" if "electrical" in tags else "electricity"
    if "energy" in tags and kind_l in ("laser", "blaster", "energy", "stun"):
        return "energy"
    return None


def resolve_companion_robot_turn(
    data: GameData,
    companion_robot: dict[str, Any] | None,
    living_monsters: list[dict[str, Any]],
    target_index: int | None = None,
    explorer_name: str = "Explorer",
    explorer_hp: int = 10,
    explorer_max_hp: int = 10,
    medical_patch_used: bool = False,
    target_energy_screen_hp: int | None = None,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Resolve the explorer's active companion robot's automatic combat turn."""
    generator = rng if rng is not None else random.Random()
    actor_explorer = (explorer_name or "Explorer").strip() or "Explorer"

    if companion_robot is None:
        return {
            "acted": False,
            "action_kind": "none",
            "target_index": None,
            "target_name": None,
            "weapon_name": None,
            "hit": False,
            "damage": 0,
            "screen_absorbed": 0,
            "target_new_energy_screen_hp": 0,
            "target_new_hp": None,
            "target_defeated": False,
            "target_stunned_turns": 0,
            "explorer_healed": 0,
            "new_explorer_hp": explorer_hp,
            "medical_patch_used": medical_patch_used,
            "degradation_tier": 0,
            "companion_robot": None,
            "flavor_line": "",
            "mechanics_line": "",
            "log": "",
            "summary": "",
        }

    robot = normalize_companion_robot(companion_robot)
    max_hp = max(1, int(robot["max_hp"]))
    cur_hp = max(0, int(robot["current_hp"]))
    quarter_thresh = max(1, int(robot.get("quarter_hp_threshold") or max(1, max_hp // 4)))
    lost_hp = max(0, max_hp - cur_hp)
    degradation_tier = min(3, lost_hp // quarter_thresh)

    alive_monsters = [
        m
        for m in (living_monsters or [])
        if m.get("alive", True) and int(m.get("hp", m.get("current_hp", 0)) or 0) > 0
    ]

    if robot["status"] == "destroyed" or cur_hp <= 0 or not alive_monsters:
        return {
            "acted": False,
            "action_kind": "none",
            "target_index": None,
            "target_name": None,
            "weapon_name": None,
            "hit": False,
            "damage": 0,
            "screen_absorbed": 0,
            "target_new_energy_screen_hp": 0,
            "target_new_hp": None,
            "target_defeated": False,
            "target_stunned_turns": 0,
            "explorer_healed": 0,
            "new_explorer_hp": explorer_hp,
            "medical_patch_used": medical_patch_used,
            "degradation_tier": degradation_tier,
            "companion_robot": robot,
            "flavor_line": "",
            "mechanics_line": "",
            "log": "",
            "summary": "",
        }

    features = set(robot.get("features") or [])
    bond_info = compute_companion_bond_info(robot)
    installed_modules = set(bond_info["installed_modules"])
    has_auto_triage = "auto-triage" in installed_modules

    # Smart AI #1: Medical Patch if explorer is hurt below 50% HP (once per encounter)
    if (
        ("medical_patch" in features or has_auto_triage)
        and not medical_patch_used
        and 0 < explorer_hp < (explorer_max_hp * 0.5)
    ):
        patch_dice_count = 2 if has_auto_triage else 1
        heal_roll = roll_dice(patch_dice_count, 6, rng=generator)
        new_explorer_hp = min(explorer_max_hp, explorer_hp + heal_roll)
        healed = max(0, new_explorer_hp - explorer_hp)
        flavor_line = narrate_companion_medical_patch(
            robot["name"],
            actor_explorer,
            healed,
            rng=generator,
        )
        triage_tag = " [Auto-Triage]" if has_auto_triage else ""
        mechanics_line = (
            f"{robot['name']} Medical Patch{triage_tag} ({patch_dice_count}d6={heal_roll}): "
            f"{actor_explorer} HP {explorer_hp} -> {new_explorer_hp}/{explorer_max_hp} "
            f"(+{healed} HP, 1/encounter used)."
        )
        return {
            "acted": True,
            "action_kind": "medical_patch",
            "target_index": None,
            "target_name": actor_explorer,
            "weapon_name": "Medical Patch",
            "hit": True,
            "damage": 0,
            "screen_absorbed": 0,
            "target_new_energy_screen_hp": 0,
            "target_new_hp": None,
            "target_defeated": False,
            "target_stunned_turns": 0,
            "explorer_healed": healed,
            "new_explorer_hp": new_explorer_hp,
            "medical_patch_used": True,
            "degradation_tier": degradation_tier,
            "companion_robot": robot,
            "flavor_line": flavor_line,
            "mechanics_line": mechanics_line,
            "log": flavor_line,
            "summary": mechanics_line,
        }

    # Smart AI #2: Select target (preferred target_index if alive, else lowest-HP living monster)
    target: dict[str, Any] | None = None
    if target_index is not None:
        target = next(
            (m for m in alive_monsters if int(m.get("index", -1)) == int(target_index)),
            None,
        )
    if target is None:
        target = min(
            alive_monsters,
            key=lambda m: (
                int(m.get("hp", m.get("current_hp", 9999)) or 9999),
                int(m.get("index", 0) or 0),
            ),
        )

    resolved_target_index = int(target.get("index", 1))
    target_name = str(target.get("name") or target.get("label") or f"Target #{resolved_target_index}")
    target_hp = max(0, int(target.get("hp", target.get("current_hp", 10)) or 0))
    resolved_screen_hp = (
        max(0, int(target_energy_screen_hp))
        if target_energy_screen_hp is not None
        else max(0, int(target.get("energy_screen_hp", 0) or 0))
    )
    target_ac = _clamp(int(target.get("ac", 10) or 10), 1, 10)
    target_immunities = target.get("immunities") if isinstance(target.get("immunities"), list) else []
    target_already_stunned = int(target.get("stunned_turns", 0) or 0) > 0

    # Smart AI #3: Select attack (prefer stun ~35% if target isn't stunned, else highest average damage)
    robot_attacks = list(robot.get("attacks") or [])
    if not robot_attacks:
        robot_attacks = [
            {
                "name": "Manipulator Claw",
                "damage_dice": "1d8",
                "attack_type": "melee",
                "flavor_kind": "blunt",
                "stun_turns": 0,
            }
        ]

    stun_attacks = [a for a in robot_attacks if int(a.get("stun_turns", 0) or 0) > 0]
    best_dmg_attack = max(robot_attacks, key=lambda a: _estimate_dice_avg(str(a.get("damage_dice") or "1d6")))
    if stun_attacks and not target_already_stunned and generator.random() < 0.35:
        chosen_attack = stun_attacks[0]
    else:
        chosen_attack = best_dmg_attack

    weapon_name = str(chosen_attack.get("name") or "Weapon")
    damage_dice = str(chosen_attack.get("damage_dice") or "1d8")
    flavor_kind = str(chosen_attack.get("flavor_kind") or "generic")
    weapon_stun = max(0, int(chosen_attack.get("stun_turns", 0) or 0))

    hit_dice = max(1, int(robot["hit_dice"]))
    sensor_bonus = 1 if "sensor_targeting" in features else 0
    bond_to_hit_bonus = int(bond_info["to_hit_bonus"])
    bond_damage_bonus = int(bond_info["damage_bonus"])
    module_to_hit_bonus = 2 if "targeting-bus" in installed_modules else 0
    module_damage_bonus = 2 if "targeting-bus" in installed_modules else 0
    to_hit_mod = sensor_bonus + bond_to_hit_bonus + module_to_hit_bonus - degradation_tier

    m2 = resolve_physical_attack_m2(
        data,
        attacker_hd=hit_dice,
        target_ac=target_ac,
        rng=generator,
    )
    raw_roll = int(m2["raw_roll"])
    needed_roll = int(m2["needed_roll"])
    hd_bracket = str(m2["hd_bracket"])
    modified_roll = raw_roll + to_hit_mod
    hit = modified_roll >= needed_roll

    mod_parts: list[str] = []
    if sensor_bonus:
        mod_parts.append("+1 Sensor Targeting")
    if bond_to_hit_bonus:
        mod_parts.append(f"+{bond_to_hit_bonus} Bond")
    if module_to_hit_bonus:
        mod_parts.append(f"+{module_to_hit_bonus} Targeting Bus")
    if degradation_tier:
        mod_parts.append(f"-{degradation_tier} Degradation")
    mod_note = f" ({', '.join(mod_parts)} -> {modified_roll})" if mod_parts else ""

    damage = 0
    screen_absorbed = 0
    target_new_energy_screen_hp = resolved_screen_hp
    target_new_hp = target_hp
    target_defeated = False
    target_stunned_turns = 0
    immune_tag: str | None = None

    if hit:
        immune_tag = _match_companion_attack_immunity(chosen_attack, target_immunities)
        if immune_tag is not None:
            hit = False
            damage = 0
            mechanics_line = (
                f"{robot['name']} {weapon_name} vs {target_name} (HD {hit_dice} [{hd_bracket}] vs AC {target_ac}: "
                f"rolled {raw_roll}{mod_note} vs {needed_roll}+) -> NO EFFECT (target immune to {immune_tag})."
            )
            flavor_line = (
                f"{robot['name']}'s {weapon_name} strikes {target_name}, "
                f"but the foe shrugs it off completely (immune to {immune_tag})!"
            )
        else:
            rolled = parse_and_roll(damage_dice, rng=generator)
            total_dmg_bonus = bond_damage_bonus + module_damage_bonus
            damage = max(1, rolled.total + total_dmg_bonus)
            screen_absorbed, target_new_energy_screen_hp, target_new_hp, target_defeated = _apply_energy_screen(
                damage, target_hp, resolved_screen_hp
            )
            target_stunned_turns = weapon_stun
            if target_defeated:
                robot["kills"] = int(robot.get("kills") or 0) + 1
            screen_note = (
                f", {screen_absorbed} absorbed by Energy Screen ({target_new_energy_screen_hp} left)"
                if screen_absorbed > 0
                else ""
            )
            dmg_bonus_parts: list[str] = []
            if bond_damage_bonus:
                dmg_bonus_parts.append(f"+{bond_damage_bonus} Bond")
            if module_damage_bonus:
                dmg_bonus_parts.append(f"+{module_damage_bonus} Targeting Bus")
            dmg_bonus_note = f" {' '.join(dmg_bonus_parts)}" if dmg_bonus_parts else ""
            stun_note = f", STUNNED {target_stunned_turns}t" if target_stunned_turns > 0 else ""
            kill_note = " [DEFEATED]" if target_defeated else ""
            mechanics_line = (
                f"{robot['name']} {weapon_name} vs {target_name} (HD {hit_dice} [{hd_bracket}] vs AC {target_ac}: "
                f"rolled {raw_roll}{mod_note} vs {needed_roll}+) -> HIT for {damage} dmg ({damage_dice}: {rolled.rolls}{dmg_bonus_note}; "
                f"HP {target_hp} -> {target_new_hp}{screen_note}{stun_note}{kill_note})."
            )
            flavor_line = narrate_companion_attack(
                robot["name"],
                weapon_name,
                target_name,
                hit=True,
                damage=damage,
                target_defeated=target_defeated,
                stunned_turns=target_stunned_turns,
                flavor_kind=flavor_kind,
                rng=generator,
            )
    else:
        mechanics_line = (
            f"{robot['name']} {weapon_name} vs {target_name} (HD {hit_dice} [{hd_bracket}] vs AC {target_ac}: "
            f"rolled {raw_roll}{mod_note}, needed {needed_roll}+) -> MISS."
        )
        flavor_line = narrate_companion_attack(
            robot["name"],
            weapon_name,
            target_name,
            hit=False,
            damage=0,
            target_defeated=False,
            stunned_turns=0,
            flavor_kind=flavor_kind,
            rng=generator,
        )

    return {
        "acted": True,
        "action_kind": "attack",
        "target_index": resolved_target_index,
        "target_name": target_name,
        "weapon_name": weapon_name,
        "hit": hit,
        "damage": damage,
        "screen_absorbed": screen_absorbed,
        "target_new_energy_screen_hp": target_new_energy_screen_hp,
        "target_new_hp": target_new_hp,
        "target_defeated": target_defeated,
        "target_stunned_turns": target_stunned_turns,
        "explorer_healed": 0,
        "new_explorer_hp": explorer_hp,
        "medical_patch_used": medical_patch_used,
        "degradation_tier": degradation_tier,
        "sensor_targeting_bonus": sensor_bonus,
        "bond_to_hit_bonus": bond_to_hit_bonus,
        "bond_damage_bonus": bond_damage_bonus,
        "module_to_hit_bonus": module_to_hit_bonus,
        "module_damage_bonus": module_damage_bonus,
        "raw_roll": raw_roll,
        "needed_roll": needed_roll,
        "modified_roll": modified_roll,
        "immune_tag": immune_tag,
        "companion_robot": robot,
        "flavor_line": flavor_line,
        "mechanics_line": mechanics_line,
        "log": flavor_line,
        "summary": mechanics_line,
    }


def resolve_monster_turn(
    data: GameData,
    creature: dict[str, Any],
    living_monsters: list[dict[str, Any]],
    total_initial_count: int,
    character_ac: int,
    character_cn: int,
    character_hp: int,
    has_total_carapace_defense: bool = False,
    character_ms: int = 10,
    force_field_hp: int = 0,
    character_name: str = "the explorer",
    absorption_hp: int = 0,
    leeched_hp: int = 0,
    character_max_hp: int | None = None,
    character_bleeding: bool = False,
    evasion_penalty: int = 0,
    ac_buff_bonus: int = 0,
    light_wave_active: bool = False,
    pain_reducer_active: bool = False,
    anti_radiation_active: bool = False,
    energy_cloak_active: bool = False,
    has_physical_reflection: bool | None = None,
    has_mental_reflection: bool | None = None,
    has_hemophilia: bool | None = None,
    has_no_poison_resistance: bool | None = None,
    regen_per_turn: int | None = None,
    incoming_damage_mult: float | None = None,
    companion_robot: dict[str, Any] | None = None,
    equipped_armor: EquippedArmor | dict[str, Any] | None = None,
    energy_absorption_per_turn: int | None = None,
    range_band: str | None = None,
    enemy_hit_penalty: int = 0,
    tactical_ac_delta: int = 0,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Resolve living monsters' structured attacks (Matrix II & Mental), conditions, reflections, barriers, hazards, and Morale."""
    generator = rng if rng is not None else random.Random()
    profile = parse_creature_combat_profile(creature)
    # In 1978 Gamma World descending AC, lower is better: positive tactical_ac_delta improves AC.
    safe_ac = _clamp(character_ac - abs(int(ac_buff_bonus or 0)) - int(tactical_ac_delta or 0), 1, 10)
    safe_cn = _clamp(character_cn, 3, 18)
    safe_ms = _clamp(character_ms, 3, 18)
    monster_range_info = compute_monster_range_modifiers(creature, range_band, profile=profile)
    range_hit_pen = max(0, -int(monster_range_info["hit_mod"]))
    extra_enemy_pen = max(0, int(enemy_hit_penalty or 0)) + range_hit_pen
    any_monster_moved = False
    remaining_ff = max(0, int(force_field_hp or 0))
    remaining_abs = max(0, int(absorption_hp or 0))
    remaining_leech = max(0, int(leeched_hp or 0))
    total_ff_absorbed = 0
    total_abs_absorbed = 0
    total_leech_absorbed = 0
    max_energy_absorption = (
        max(0, int(energy_absorption_per_turn))
        if energy_absorption_per_turn is not None
        else get_equipped_armor_energy_absorption(equipped_armor)
    )
    remaining_energy_absorption = max_energy_absorption
    total_armor_energy_absorbed = 0

    comp_state: dict[str, Any] | None = (
        normalize_companion_robot(companion_robot) if companion_robot is not None else None
    )
    companion_destroyed = False

    eff_evasion_pen = max(0, int(evasion_penalty or 0))
    eff_phys_refl = bool(has_physical_reflection)
    eff_ment_refl = bool(has_mental_reflection)
    eff_hemophilia = bool(has_hemophilia)
    eff_no_poison_res = bool(has_no_poison_resistance)
    eff_regen = max(0, int(regen_per_turn or 0))
    bleeding_now = bool(character_bleeding)

    # Resolve incoming damage multiplier cleanly without double-halving Total Carapace
    if incoming_damage_mult is not None:
        eff_dmg_mult = float(incoming_damage_mult)
    elif has_total_carapace_defense:
        eff_dmg_mult = 0.5
    else:
        eff_dmg_mult = 1.0
    if pain_reducer_active and eff_dmg_mult > 1.0:
        eff_dmg_mult = 1.0

    active_monsters = [m for m in living_monsters if m.get("alive", True)]
    log_lines: list[str] = []
    log_entries: list[dict[str, str]] = []
    condition_events: list[str] = []
    pending_condition_specs: list[dict[str, Any]] = []
    monsters_status: list[dict[str, Any]] = []

    is_fearless = _is_fearless_creature(creature, profile)
    morale: dict[str, Any] = {
        "checked": False,
        "fearless": is_fearless,
        "rolls": [],
        "total": None,
        "threshold": 7,
        "outcome": "not_checked",
        "retreated": False,
        "note": "Morale check not triggered (more than half of group remains).",
    }

    morale_retreated: bool | None = None
    fearless_held_firm = False
    if active_monsters and total_initial_count > 0 and len(active_monsters) <= total_initial_count / 2:
        if is_fearless:
            fearless_held_firm = True
            morale = {
                "checked": False,
                "fearless": True,
                "rolls": [],
                "total": None,
                "threshold": 7,
                "outcome": "fearless_holds",
                "retreated": False,
                "note": (
                    f"Morale check skipped (Fearless / Relentless): "
                    f"{creature['name']} never retreats and fights to the death!"
                ),
            }
            log_lines.append(morale["note"])
        else:
            morale_rolls = roll_individual(2, 6, rng=generator)
            morale_total = sum(morale_rolls)
            retreated = morale_total > 7
            morale_retreated = retreated
            morale = {
                "checked": True,
                "fearless": False,
                "rolls": morale_rolls,
                "total": morale_total,
                "threshold": 7,
                "outcome": "retreats" if retreated else "holds",
                "retreated": retreated,
                "note": (
                    f"Morale check (2d6 {morale_rolls} = {morale_total} > 7): "
                    f"{creature['name']} force breaks and RETREATS!"
                    if retreated
                    else f"Morale check (2d6 {morale_rolls} = {morale_total} <= 7): "
                    f"{creature['name']} force HOLDS its ground!"
                ),
            }
            log_lines.append(morale["note"])
            if retreated:
                flavor_rng = random.Random(generator.getrandbits(32))
                morale_flavor = narrate_monster_morale(
                    creature_name=creature["name"],
                    retreated=True,
                    rng=flavor_rng,
                )
                log_entries.append(
                    {
                        "tone": "ok",
                        "flavor": morale_flavor,
                        "mechanics": morale["note"],
                        "text": morale["note"],
                    }
                )
                retreat_status = [
                    {
                        "index": int(m.get("index", i)),
                        "hp": int(m.get("current_hp", m.get("hp", m.get("max_hp", 1)))),
                        "stunned_turns": max(0, int(m.get("stunned_turns", 0) or 0)),
                        "tear_gas_turns": max(0, int(m.get("tear_gas_turns", 0) or 0)),
                        "reflected_damage": 0,
                    }
                    for i, m in enumerate(active_monsters, start=1)
                ]
                return {
                    "creature_slug": creature["slug"],
                    "creature_name": creature["name"],
                    "morale": morale,
                    "attacks": [],
                    "total_damage": 0,
                    "armor_energy_absorbed": 0,
                    "remaining_energy_absorption": remaining_energy_absorption,
                    "energy_absorption_per_turn": max_energy_absorption,
                    "force_field_absorbed": 0,
                    "remaining_force_field_hp": remaining_ff,
                    "absorption_absorbed": 0,
                    "remaining_absorption_hp": remaining_abs,
                    "leeched_absorbed": 0,
                    "remaining_leeched_hp": remaining_leech,
                    "previous_character_hp": character_hp,
                    "new_character_hp": character_hp,
                    "character_defeated": character_hp <= 0,
                    "hazard_death": False,
                    "character_paralyzed": False,
                    "paralysis_turns": 0,
                    "character_bleeding": bleeding_now,
                    "carapace_active": has_total_carapace_defense,
                    "condition_events": [],
                    "monsters_status": retreat_status,
                    "companion_robot": comp_state,
                    "companion_destroyed": False,
                    "range_band": range_band,
                    "monster_range_note": None,
                    "log_lines": log_lines,
                    "log_entries": log_entries,
                }

    profile_attacks: list[dict[str, Any]] = profile.get("attacks") or [
        _normalize_structured_attack(
            {
                "name": "Attack",
                "count": 1,
                "damage_dice": profile["damage_dice"],
                "attack_type": "melee",
                "flavor_kind": "generic",
                "poison_intensity": profile["poison_intensity"],
                "poison_random": profile["poison_random"],
                "poison_paralytic": profile["poison_paralytic"],
                "radiation_intensity": profile["radiation_intensity"],
                "radiation_random": profile["radiation_random"],
            }
        )
    ]
    attack_mode = profile.get("attack_mode", "all")

    attacks: list[dict[str, Any]] = []
    narration_meta: list[dict[str, Any]] = []
    total_damage = 0
    hazard_death = False
    character_paralyzed = False
    target_label = (character_name or "the explorer").strip() or "the explorer"

    for idx, monster in enumerate(active_monsters, start=1):
        m_idx = int(monster.get("index", idx))
        label = str(monster.get("label") or f"{creature['name']} #{m_idx}")
        m_hp = int(monster.get("current_hp", monster.get("hp", monster.get("max_hp", 10))))
        m_stun = max(0, int(monster.get("stunned_turns", 0) or 0))
        m_tg = max(0, int(monster.get("tear_gas_turns", 0) or 0))
        m_reflected = 0

        # Stunned monsters skip their entire attack turn and decrement stunned_turns by 1
        if m_stun > 0:
            m_stun -= 1
            if m_tg > 0:
                m_tg -= 1
            pending_condition_specs.append(
                {
                    "event_kind": "stunned_skip",
                    "actor": label,
                    "target": target_label,
                    "source": "stun",
                    "amount": 0,
                    "remaining": 0,
                    "turns": m_stun,
                    "tone": "info",
                    "mechanics": f"{label} is STUNNED and skips its turn ({m_stun} turn(s) remaining).",
                }
            )
            monsters_status.append(
                {
                    "index": m_idx,
                    "hp": m_hp,
                    "stunned_turns": m_stun,
                    "tear_gas_turns": m_tg,
                    "reflected_damage": 0,
                }
            )
            continue

        any_monster_moved = True
        roll_penalty = eff_evasion_pen + (2 if m_tg > 0 else 0) + extra_enemy_pen

        # Decide whether this monster targets the active Companion Robot or the Explorer
        target_robot = False
        if (
            comp_state is not None
            and comp_state["status"] != "destroyed"
            and comp_state["current_hp"] > 0
        ):
            if (character_hp - total_damage) <= 0 or hazard_death:
                target_robot = True
            else:
                robot_prob = (
                    0.50 if "frontline_guard" in (comp_state.get("features") or []) else 0.40
                )
                target_robot = generator.random() < robot_prob

        if attack_mode == "choose":
            chosen_spec = (
                profile_attacks[0]
                if len(profile_attacks) == 1
                else generator.choice(profile_attacks)
            )
            scheduled_specs = [chosen_spec] * max(1, int(chosen_spec.get("count", 1)))
        else:
            scheduled_specs = []
            for spec in profile_attacks:
                scheduled_specs.extend([spec] * max(1, int(spec.get("count", 1))))

        for spec in scheduled_specs:
            atk_name = str(spec.get("name") or "Attack")
            atk_type = str(spec.get("attack_type") or "melee").lower()
            flavor_kind = str(spec.get("flavor_kind") or "generic").lower()
            atk_dmg_dice = str(spec.get("damage_dice") or "0").strip()
            special_note = spec.get("special_note")

            # Companion Robot Target Branch
            if (
                target_robot
                and comp_state is not None
                and comp_state["status"] != "destroyed"
                and comp_state["current_hp"] > 0
            ):
                comp_name = str(comp_state["name"])
                comp_ac = _clamp(int(comp_state["armor_class"]), 1, 10)
                robot_pen = (2 if m_tg > 0 else 0) + extra_enemy_pen
                robot_pen_note = f"-{robot_pen}" if robot_pen > 0 else ""

                if atk_type == "mental":
                    mechanics_line = (
                        f"{atk_name} vs {comp_name}: IMMUNE "
                        "(Robotic chassis is immune to mental attacks; 0 dmg)."
                    )
                    line = (
                        f"{label}'s {atk_name} has NO EFFECT on {comp_name} "
                        "(immune to mental attacks)."
                    )
                    log_lines.append(line)
                    attacks.append(
                        {
                            "monster_index": m_idx,
                            "monster_label": label,
                            "target": "companion",
                            "target_name": comp_name,
                            "attack_name": atk_name,
                            "attack_type": atk_type,
                            "flavor_kind": "psychic",
                            "attacker_hd": profile["hit_dice"],
                            "hd_bracket": None,
                            "target_ac": comp_ac,
                            "needed_roll": None,
                            "raw_roll": None,
                            "hit": False,
                            "damage_dice": atk_dmg_dice,
                            "damage_rolls": [],
                            "raw_damage": 0,
                            "carapace_halved": False,
                            "armor_energy_absorbed": 0,
                            "force_field_absorbed": 0,
                            "absorption_absorbed": 0,
                            "leeched_absorbed": 0,
                            "reflected_damage": 0,
                            "negated_by_light_wave": False,
                            "damage": 0,
                            "screen_absorbed": 0,
                            "companion_immune": "mental",
                            "companion_hp_after": comp_state["current_hp"],
                            "companion_screen_after": comp_state["energy_screen_hp"],
                            "companion_destroyed": False,
                            "poison": None,
                            "radiation": None,
                            "special_note": special_note,
                            "flavor_line": "",
                            "mechanics_line": mechanics_line,
                            "log_line": line,
                        }
                    )
                    narration_meta.append(
                        {
                            "is_companion": True,
                            "companion_immunity": "mental",
                            "companion_name": comp_name,
                            "monster": label,
                            "attack_name": atk_name,
                            "flavor_kind": "psychic",
                            "hit": False,
                            "damage": 0,
                            "screen_absorbed": 0,
                            "screen_left": comp_state["energy_screen_hp"],
                            "hp_left": comp_state["current_hp"],
                            "degraded_tier": 0,
                            "destroyed": False,
                            "poison_immune": False,
                            "mechanics_line": mechanics_line,
                            "log_line": line,
                        }
                    )
                    continue

                m2 = resolve_physical_attack_m2(
                    data,
                    attacker_hd=profile["hit_dice"],
                    target_ac=comp_ac,
                    rng=generator,
                )
                hd_bracket = m2["hd_bracket"]
                needed_roll = m2["needed_roll"]
                raw_roll = m2["raw_roll"]
                hit = (int(raw_roll) - robot_pen) >= int(needed_roll) if robot_pen > 0 else bool(m2["hit"])

                raw_damage = 0
                damage_rolls: list[int] = []
                screen_absorbed = 0
                hull_damage = 0
                degraded_tier = 0
                destroyed_now = False
                poison_immune = False
                radiation_immune = False

                if hit:
                    if atk_dmg_dice not in ("0", "", "none", "special"):
                        try:
                            rolled = parse_and_roll(atk_dmg_dice, rng=generator)
                            raw_damage = max(1, rolled.total)
                            damage_rolls = list(rolled.rolls)
                        except ValueError:
                            raw_damage = 0

                    rem = raw_damage
                    if comp_state["energy_screen_hp"] > 0 and rem > 0:
                        screen_absorbed = min(comp_state["energy_screen_hp"], rem)
                        comp_state["energy_screen_hp"] -= screen_absorbed
                        rem -= screen_absorbed

                    hull_damage = rem
                    if hull_damage > 0:
                        comp_state["current_hp"] = max(0, comp_state["current_hp"] - hull_damage)
                        comp_state["hit_points"] = comp_state["current_hp"]

                    lost_hp = max(0, comp_state["max_hp"] - comp_state["current_hp"])
                    degraded_tier = min(
                        3, lost_hp // max(1, int(comp_state["quarter_hp_threshold"]))
                    )

                    if comp_state["current_hp"] <= 0:
                        comp_state["current_hp"] = 0
                        comp_state["hit_points"] = 0
                        comp_state["energy_screen_hp"] = 0
                        comp_state["status"] = "destroyed"
                        comp_state["destroyed_at"] = int(time.time())
                        destroyed_now = True
                        companion_destroyed = True

                    extra_notes: list[str] = []
                    if screen_absorbed > 0:
                        extra_notes.append(
                            f"{screen_absorbed} absorbed by Energy Screen ({comp_state['energy_screen_hp']} left)"
                        )
                    if degraded_tier > 0 and not destroyed_now:
                        extra_notes.append(f"Degraded -{degraded_tier}")
                    if destroyed_now:
                        extra_notes.append("DESTROYED")

                    if spec["poison_intensity"] is not None or spec["poison_random"]:
                        poison_immune = True
                        extra_notes.append("Poison IMMUNE (inorganic chassis)")
                    if spec["radiation_intensity"] is not None or spec["radiation_random"]:
                        radiation_immune = True
                        extra_notes.append("Radiation Shielded (0 biological dmg)")

                    notes_suffix = f" | {', '.join(extra_notes)}" if extra_notes else ""
                    mechanics_line = (
                        f"{atk_name} vs {comp_name} (HD {profile['hit_dice']} [{hd_bracket}] vs AC {comp_ac}: "
                        f"rolled {raw_roll}{robot_pen_note} vs {needed_roll}+) -> "
                        f"{hull_damage} hull dmg ({atk_dmg_dice}; HP {comp_state['current_hp']}/{comp_state['max_hp']}"
                        f"{notes_suffix})"
                    )
                    line = (
                        f"{label} HITS {comp_name} with {atk_name} for {raw_damage} damage "
                        f"(Chassis HP {comp_state['current_hp']}/{comp_state['max_hp']}{notes_suffix})."
                    )
                else:
                    mechanics_line = (
                        f"{atk_name} vs {comp_name} (HD {profile['hit_dice']} [{hd_bracket}] vs AC {comp_ac}: "
                        f"rolled {raw_roll}{robot_pen_note}, needed {needed_roll}+) -> MISS"
                    )
                    line = (
                        f"{label} MISSES {comp_name} with {atk_name} "
                        f"(rolled {raw_roll}{robot_pen_note}, needed {needed_roll}+)."
                    )

                log_lines.append(line)
                attacks.append(
                    {
                        "monster_index": m_idx,
                        "monster_label": label,
                        "target": "companion",
                        "target_name": comp_name,
                        "attack_name": atk_name,
                        "attack_type": atk_type,
                        "flavor_kind": flavor_kind,
                        "attacker_hd": profile["hit_dice"],
                        "hd_bracket": hd_bracket,
                        "target_ac": comp_ac,
                        "needed_roll": needed_roll,
                        "raw_roll": raw_roll,
                        "hit": hit,
                        "damage_dice": atk_dmg_dice,
                        "damage_rolls": damage_rolls,
                        "raw_damage": raw_damage,
                        "carapace_halved": False,
                        "armor_energy_absorbed": 0,
                        "force_field_absorbed": 0,
                        "absorption_absorbed": 0,
                        "leeched_absorbed": 0,
                        "reflected_damage": 0,
                        "negated_by_light_wave": False,
                        "damage": hull_damage,
                        "screen_absorbed": screen_absorbed,
                        "companion_hp_after": comp_state["current_hp"],
                        "companion_screen_after": comp_state["energy_screen_hp"],
                        "companion_degraded_tier": degraded_tier,
                        "companion_destroyed": destroyed_now,
                        "companion_immune": (
                            "poison"
                            if poison_immune
                            else ("radiation" if radiation_immune else None)
                        ),
                        "poison": (
                            {"outcome": "immune", "label": "Immune (Robotic Chassis)", "damage_total": 0, "is_death": False}
                            if poison_immune
                            else None
                        ),
                        "radiation": (
                            {"outcome": "immune", "label": "Shielded (Robotic Chassis)", "damage_total": 0, "is_death": False}
                            if radiation_immune
                            else None
                        ),
                        "special_note": special_note,
                        "flavor_line": "",
                        "mechanics_line": mechanics_line,
                        "log_line": line,
                    }
                )
                narration_meta.append(
                    {
                        "is_companion": True,
                        "companion_immunity": None,
                        "companion_name": comp_name,
                        "monster": label,
                        "attack_name": atk_name,
                        "flavor_kind": flavor_kind,
                        "hit": hit,
                        "damage": hull_damage,
                        "screen_absorbed": screen_absorbed,
                        "screen_left": comp_state["energy_screen_hp"],
                        "hp_left": comp_state["current_hp"],
                        "degraded_tier": degraded_tier,
                        "destroyed": destroyed_now,
                        "poison_immune": poison_immune,
                        "mechanics_line": mechanics_line,
                        "log_line": line,
                    }
                )
                continue

            atk_name_lower = atk_name.lower()
            is_laser_or_light = flavor_kind == "laser" or "laser" in atk_name_lower or "light" in atk_name_lower
            is_energy_attack = (
                is_laser_or_light
                or flavor_kind in ("energy", "radiation", "heat", "electrical", "fire", "plasma", "blaster")
                or any(
                    tok in atk_name_lower
                    for tok in (
                        "laser",
                        "blaster",
                        "energy",
                        "plasma",
                        "beam",
                        "heat",
                        "electric",
                        "electrical",
                        "lightning",
                        "fire",
                        "flame",
                        "fiery",
                        "immolation",
                        "thermal",
                        "radiation",
                    )
                )
            )

            hit = False
            damage = 0
            raw_damage = 0
            carapace_halved = False
            armor_energy_absorbed = 0
            ff_absorbed = 0
            ff_broken = False
            ff_left_after = remaining_ff
            abs_absorbed = 0
            leech_absorbed = 0
            reflected_this_hit = 0
            negated_by_light_wave = False
            damage_rolls: list[int] = []
            poison_result: dict[str, Any] | None = None
            radiation_result: dict[str, Any] | None = None
            hd_bracket: str | None = None
            needed_roll: int | None = None
            raw_roll: int | None = None
            mental_extra: dict[str, Any] = {}

            if atk_type == "mental":
                atk_ms = _clamp(
                    int(spec.get("mental_attack_ms") or profile["mental_strength"]),
                    3,
                    18,
                )
                mental_res = resolve_mental_attack(
                    data,
                    attacker_ms=atk_ms,
                    defender_ms=safe_ms,
                    rng=generator,
                )
                hit = bool(mental_res["hit"])
                needed_roll = mental_res["needed_roll"]
                raw_roll = mental_res["raw_roll"]
                mental_extra = {
                    "attacker_ms": atk_ms,
                    "defender_ms": safe_ms,
                    "auto_hit": bool(mental_res["auto_hit"]),
                    "no_effect": bool(mental_res["no_effect"]),
                }

                if mental_res["auto_hit"]:
                    roll_desc = "Auto-Hit (A)"
                elif mental_res["no_effect"]:
                    roll_desc = "No Effect (NE)"
                else:
                    roll_desc = f"rolled {raw_roll} vs {needed_roll}+"

                if hit:
                    if atk_dmg_dice not in ("0", "", "none", "special"):
                        try:
                            rolled = parse_and_roll(atk_dmg_dice, rng=generator)
                            raw_damage = max(1, rolled.total)
                            damage_rolls = list(rolled.rolls)
                        except ValueError:
                            raw_damage = 0

                    if eff_ment_refl:
                        reflected_this_hit = raw_damage
                        m_reflected += reflected_this_hit
                        m_hp = max(0, m_hp - reflected_this_hit)
                        damage = 0
                        pending_condition_specs.append(
                            {
                                "event_kind": "mental_reflection",
                                "actor": target_label,
                                "target": label,
                                "source": atk_name,
                                "amount": reflected_this_hit,
                                "remaining": m_hp,
                                "turns": 0,
                                "tone": "ok",
                                "mechanics": (
                                    f"Mental Reflection bounces {label}'s {atk_name} back for "
                                    f"{reflected_this_hit} damage (Monster HP -> {m_hp})."
                                ),
                            }
                        )
                        mechanics_line = (
                            f"{atk_name} (Mental MS {atk_ms} vs MS {safe_ms}: {roll_desc}) "
                            f"-> REFLECTED ({reflected_this_hit} dmg back to {label})"
                        )
                        line = (
                            f"{label}'s {atk_name} is REFLECTED back onto {label} "
                            f"for {reflected_this_hit} damage!"
                        )
                    else:
                        rem = raw_damage
                        if remaining_abs > 0 and rem > 0:
                            abs_absorbed = min(remaining_abs, rem)
                            remaining_abs -= abs_absorbed
                            total_abs_absorbed += abs_absorbed
                            rem -= abs_absorbed
                            pending_condition_specs.append(
                                {
                                    "event_kind": "absorption_block",
                                    "actor": target_label,
                                    "target": label,
                                    "source": atk_name,
                                    "amount": abs_absorbed,
                                    "remaining": remaining_abs,
                                    "turns": 0,
                                    "tone": "info",
                                    "mechanics": f"Absorption absorbs {abs_absorbed} from {atk_name} ({remaining_abs} left).",
                                }
                            )
                        if remaining_leech > 0 and rem > 0:
                            leech_absorbed = min(remaining_leech, rem)
                            remaining_leech -= leech_absorbed
                            total_leech_absorbed += leech_absorbed
                            rem -= leech_absorbed
                            pending_condition_specs.append(
                                {
                                    "event_kind": "leeched_hp_block",
                                    "actor": target_label,
                                    "target": label,
                                    "source": atk_name,
                                    "amount": leech_absorbed,
                                    "remaining": remaining_leech,
                                    "turns": 0,
                                    "tone": "info",
                                    "mechanics": f"Leeched HP absorbs {leech_absorbed} from {atk_name} ({remaining_leech} left).",
                                }
                            )
                        damage = rem
                        total_damage += damage
                        if raw_damage > 0:
                            mechanics_line = (
                                f"{atk_name} (Mental MS {atk_ms} vs MS {safe_ms}: {roll_desc}) "
                                f"-> {damage} dmg ({atk_dmg_dice})"
                            )
                            line = f"{label} HITS with {atk_name} (MS {atk_ms} vs MS {safe_ms}: {roll_desc}) for {damage} damage ({atk_dmg_dice})."
                        else:
                            note_part = f": {special_note}" if special_note else ""
                            mechanics_line = f"{atk_name} (Mental MS {atk_ms} vs MS {safe_ms}: {roll_desc}) -> HIT{note_part}"
                            line = f"{label} HITS with {atk_name} (MS {atk_ms} vs MS {safe_ms}: {roll_desc}){note_part}."
                else:
                    mechanics_line = f"{atk_name} (Mental MS {atk_ms} vs MS {safe_ms}: {roll_desc}) -> MISS"
                    line = f"{label} MISSES with {atk_name} (MS {atk_ms} vs MS {safe_ms}: {roll_desc})."
            else:
                m2 = resolve_physical_attack_m2(
                    data,
                    attacker_hd=profile["hit_dice"],
                    target_ac=safe_ac,
                    rng=generator,
                )
                hd_bracket = m2["hd_bracket"]
                needed_roll = m2["needed_roll"]
                raw_roll = m2["raw_roll"]
                if roll_penalty > 0:
                    hit = (int(raw_roll) - roll_penalty) >= int(needed_roll)
                else:
                    hit = bool(m2["hit"])

                pen_note = f"-{roll_penalty}" if roll_penalty > 0 else ""

                if hit:
                    if light_wave_active and is_laser_or_light:
                        negated_by_light_wave = True
                        raw_damage = 0
                        damage = 0
                        mechanics_line = (
                            f"{atk_name} (HD {profile['hit_dice']} [{hd_bracket}] vs AC {safe_ac}: "
                            f"rolled {raw_roll}{pen_note} vs {needed_roll}+) -> NEGATED by Light Wave Manipulation"
                        )
                        line = (
                            f"{label}'s {atk_name} is completely NEGATED by {target_label}'s Light Wave Manipulation!"
                        )
                    else:
                        if atk_dmg_dice not in ("0", "", "none", "special"):
                            try:
                                rolled = parse_and_roll(atk_dmg_dice, rng=generator)
                                raw_damage = max(1, rolled.total)
                                damage_rolls = list(rolled.rolls)
                            except ValueError:
                                raw_damage = 0

                        if eff_phys_refl and is_energy_attack:
                            reflected_this_hit = raw_damage
                            m_reflected += reflected_this_hit
                            m_hp = max(0, m_hp - reflected_this_hit)
                            damage = 0
                            pending_condition_specs.append(
                                {
                                    "event_kind": "physical_reflection",
                                    "actor": target_label,
                                    "target": label,
                                    "source": atk_name,
                                    "amount": reflected_this_hit,
                                    "remaining": m_hp,
                                    "turns": 0,
                                    "tone": "ok",
                                    "mechanics": (
                                        f"Physical Reflection bounces {label}'s {atk_name} back for "
                                        f"{reflected_this_hit} damage (Monster HP -> {m_hp})."
                                    ),
                                }
                            )
                            mechanics_line = (
                                f"{atk_name} (HD {profile['hit_dice']} [{hd_bracket}] vs AC {safe_ac}: "
                                f"rolled {raw_roll}{pen_note} vs {needed_roll}+) "
                                f"-> REFLECTED ({reflected_this_hit} dmg back to {label})"
                            )
                            line = (
                                f"{label}'s {atk_name} is REFLECTED off {target_label}'s skin "
                                f"back onto {label} for {reflected_this_hit} damage!"
                            )
                        else:
                            mods_notes: list[str] = []
                            after_mods = raw_damage

                            # Incoming damage multiplier (Total Carapace 0.5x, Double Physical Pain 2.0x, etc.)
                            if raw_damage > 0 and eff_dmg_mult != 1.0:
                                if eff_dmg_mult < 1.0:
                                    after_mods = max(1, int(raw_damage * eff_dmg_mult))
                                    if has_total_carapace_defense:
                                        carapace_halved = True
                                        mods_notes.append(f"halved from {raw_damage} by Total Carapace")
                                    else:
                                        mods_notes.append(f"scaled {eff_dmg_mult}x from {raw_damage}")
                                else:
                                    after_mods = int(round(raw_damage * eff_dmg_mult))
                                    mods_notes.append(f"amplified {eff_dmg_mult}x from {raw_damage}")

                            # Energy Cloak halves energy/laser/radiation damage
                            if energy_cloak_active and is_energy_attack and after_mods > 0:
                                before_cloak = after_mods
                                after_mods = max(1, after_mods // 2)
                                mods_notes.append(f"halved from {before_cloak} by Energy Cloak")

                            # Pain Reducer subtracts 2 physical damage
                            if pain_reducer_active and after_mods > 0:
                                after_mods = max(0, after_mods - 2)
                                mods_notes.append("-2 Pain Reducer")

                            # Strict absorption order: Powered Armor Energy Field -> Force Field -> Absorption -> Leeched HP -> Explorer HP
                            rem = after_mods
                            if is_energy_attack and remaining_energy_absorption > 0 and rem > 0:
                                armor_energy_absorbed = min(remaining_energy_absorption, rem)
                                remaining_energy_absorption -= armor_energy_absorbed
                                total_armor_energy_absorbed += armor_energy_absorbed
                                rem -= armor_energy_absorbed
                                mods_notes.append(
                                    f"{armor_energy_absorbed} absorbed by Powered Armor Field "
                                    f"({remaining_energy_absorption} energy/turn left)"
                                )

                            if remaining_ff > 0 and rem > 0:
                                ff_absorbed = min(remaining_ff, rem)
                                remaining_ff -= ff_absorbed
                                total_ff_absorbed += ff_absorbed
                                rem -= ff_absorbed
                                ff_broken = remaining_ff == 0
                                ff_left_after = remaining_ff
                                mods_notes.append(
                                    f"{ff_absorbed} absorbed by Force Field ({ff_left_after} HP left)"
                                )
                            else:
                                ff_left_after = remaining_ff

                            if remaining_abs > 0 and rem > 0:
                                abs_absorbed = min(remaining_abs, rem)
                                remaining_abs -= abs_absorbed
                                total_abs_absorbed += abs_absorbed
                                rem -= abs_absorbed
                                mods_notes.append(
                                    f"{abs_absorbed} absorbed by Absorption ({remaining_abs} HP left)"
                                )
                                pending_condition_specs.append(
                                    {
                                        "event_kind": "absorption_block",
                                        "actor": target_label,
                                        "target": label,
                                        "source": atk_name,
                                        "amount": abs_absorbed,
                                        "remaining": remaining_abs,
                                        "turns": 0,
                                        "tone": "info",
                                        "mechanics": f"Absorption absorbs {abs_absorbed} from {atk_name} ({remaining_abs} left).",
                                    }
                                )

                            if remaining_leech > 0 and rem > 0:
                                leech_absorbed = min(remaining_leech, rem)
                                remaining_leech -= leech_absorbed
                                total_leech_absorbed += leech_absorbed
                                rem -= leech_absorbed
                                mods_notes.append(
                                    f"{leech_absorbed} absorbed by Leeched HP ({remaining_leech} HP left)"
                                )
                                pending_condition_specs.append(
                                    {
                                        "event_kind": "leeched_hp_block",
                                        "actor": target_label,
                                        "target": label,
                                        "source": atk_name,
                                        "amount": leech_absorbed,
                                        "remaining": remaining_leech,
                                        "turns": 0,
                                        "tone": "info",
                                        "mechanics": f"Leeched HP absorbs {leech_absorbed} from {atk_name} ({remaining_leech} left).",
                                    }
                                )

                            damage = rem
                            total_damage += damage
                            if eff_hemophilia and damage > 0:
                                bleeding_now = True

                            mods_suffix = f", {', '.join(mods_notes)}" if mods_notes else ""
                            atk_label = f" [{atk_name}]" if atk_name.lower() != "attack" else ""
                            if raw_damage > 0:
                                mechanics_line = (
                                    f"{atk_name} (HD {profile['hit_dice']} [{hd_bracket}] vs AC {safe_ac}: "
                                    f"rolled {raw_roll}{pen_note} vs {needed_roll}+) -> {damage} dmg ({atk_dmg_dice}{mods_suffix})"
                                )
                                line = (
                                    f"{label}{atk_label} HITS (HD {profile['hit_dice']} [{hd_bracket}] vs AC {safe_ac}: "
                                    f"rolled {raw_roll}{pen_note} vs {needed_roll}+) "
                                    f"for {damage} damage ({atk_dmg_dice}{mods_suffix})."
                                )
                            else:
                                note_part = f" ({special_note})" if special_note else ""
                                mechanics_line = (
                                    f"{atk_name} (HD {profile['hit_dice']} [{hd_bracket}] vs AC {safe_ac}: "
                                    f"rolled {raw_roll}{pen_note} vs {needed_roll}+) -> HIT{note_part}"
                                )
                                line = (
                                    f"{label}{atk_label} HITS (HD {profile['hit_dice']} [{hd_bracket}] vs AC {safe_ac}: "
                                    f"rolled {raw_roll}{pen_note} vs {needed_roll}+){note_part}."
                                )
                else:
                    atk_label = f" [{atk_name}]" if atk_name.lower() != "attack" else ""
                    mechanics_line = (
                        f"{atk_name} (HD {profile['hit_dice']} [{hd_bracket}] vs AC {safe_ac}: "
                        f"rolled {raw_roll}{pen_note}, needed {needed_roll}+) -> MISS"
                    )
                    line = (
                        f"{label}{atk_label} MISSES (HD {profile['hit_dice']} [{hd_bracket}] vs AC {safe_ac}: "
                        f"rolled {raw_roll}{pen_note}, needed {needed_roll}+)."
                    )

            # Hazard checks on hit (skip physical contact poison if Force Field completely stopped a physical blow,
            # or if attack was negated/reflected)
            poison_blocked_by_ff = raw_damage > 0 and ff_absorbed > 0 and damage == 0
            if hit and not negated_by_light_wave and reflected_this_hit == 0:
                if (spec["poison_intensity"] is not None or spec["poison_random"]) and not poison_blocked_by_ff:
                    p_int = (
                        spec["poison_intensity"]
                        if spec["poison_intensity"] is not None
                        else roll_dice(3, 6, rng=generator)
                    )
                    poison_result = resolve_poison(
                        data,
                        intensity=p_int,
                        constitution=safe_cn,
                        rng=generator,
                    )
                    if eff_no_poison_res and poison_result.get("outcome") != "no_effect":
                        hazard_death = True
                        poison_result = {
                            **poison_result,
                            "is_death": True,
                            "label": "LETHAL (No Resistance to Poison)",
                        }
                        hazard_txt = (
                            f"Poison (Int {p_int} vs CN {safe_cn}): "
                            f"LETHAL! (No Resistance to Poison — drops explorer to 0 HP)"
                        )
                    elif spec.get("poison_paralytic"):
                        if poison_result.get("outcome") != "no_effect":
                            character_paralyzed = True
                            poison_result = {
                                **poison_result,
                                "is_death": False,
                                "damage_total": 0,
                                "paralyzed": True,
                                "label": "PARALYZED (Non-lethal paralytic venom)",
                            }
                            hazard_txt = (
                                f"Paralytic Poison (Int {p_int} vs CN {safe_cn}): "
                                f"VICTIM PARALYZED! (Non-lethal; see creature paralysis rules.)"
                            )
                        else:
                            poison_result = {**poison_result, "paralyzed": False}
                            hazard_txt = f"Paralytic Poison (Int {p_int} vs CN {safe_cn}): Resisted (No Effect)."
                    else:
                        if poison_result.get("damage_total"):
                            total_damage += int(poison_result["damage_total"])
                        if poison_result.get("is_death"):
                            hazard_death = True
                        hazard_txt = f"Poison (Int {p_int} vs CN {safe_cn}): {poison_result['label']}."
                    line = f"{line} {hazard_txt}"
                    mechanics_line = f"{mechanics_line} | {hazard_txt}"

                if spec["radiation_intensity"] is not None or spec["radiation_random"]:
                    if anti_radiation_active:
                        radiation_result = {
                            "outcome": "blocked",
                            "label": "Blocked by Anti-Radiation Serum",
                            "damage_total": 0,
                            "is_death": False,
                        }
                        rad_txt = "Radiation: Blocked by Anti-Radiation Serum (0 dmg)."
                    else:
                        r_int = (
                            spec["radiation_intensity"]
                            if spec["radiation_intensity"] is not None
                            else roll_dice(3, 6, rng=generator)
                        )
                        radiation_result = resolve_radiation(
                            data,
                            intensity=r_int,
                            constitution=safe_cn,
                            rng=generator,
                        )
                        if radiation_result.get("damage_total"):
                            r_dmg = int(radiation_result["damage_total"])
                            if energy_cloak_active and r_dmg > 0:
                                r_dmg = max(1, r_dmg // 2)
                                radiation_result = {
                                    **radiation_result,
                                    "damage_total": r_dmg,
                                    "label": f"{radiation_result['label']} (halved by Energy Cloak -> {r_dmg} HP)",
                                }
                            if remaining_energy_absorption > 0 and r_dmg > 0:
                                rad_armor_abs = min(remaining_energy_absorption, r_dmg)
                                remaining_energy_absorption -= rad_armor_abs
                                total_armor_energy_absorbed += rad_armor_abs
                                armor_energy_absorbed += rad_armor_abs
                                r_dmg -= rad_armor_abs
                                radiation_result = {
                                    **radiation_result,
                                    "damage_total": r_dmg,
                                    "armor_energy_absorbed": rad_armor_abs,
                                    "label": (
                                        f"{radiation_result['label']} "
                                        f"({rad_armor_abs} absorbed by Powered Armor Field -> {r_dmg} HP)"
                                    ),
                                }
                            total_damage += r_dmg
                        if radiation_result.get("is_death"):
                            hazard_death = True
                        rad_txt = f"Radiation (Int {r_int} vs CN {safe_cn}): {radiation_result['label']}."
                    line = f"{line} {rad_txt}"
                    mechanics_line = f"{mechanics_line} | {rad_txt}"

            log_lines.append(line)
            attacks.append(
                {
                    "monster_index": m_idx,
                    "monster_label": label,
                    "attack_name": atk_name,
                    "attack_type": atk_type,
                    "flavor_kind": flavor_kind,
                    "attacker_hd": profile["hit_dice"],
                    "hd_bracket": hd_bracket,
                    "target_ac": safe_ac,
                    "needed_roll": needed_roll,
                    "raw_roll": raw_roll,
                    "hit": hit,
                    "damage_dice": atk_dmg_dice,
                    "damage_rolls": damage_rolls,
                    "raw_damage": raw_damage,
                    "carapace_halved": carapace_halved,
                    "armor_energy_absorbed": armor_energy_absorbed,
                    "force_field_absorbed": ff_absorbed,
                    "absorption_absorbed": abs_absorbed,
                    "leeched_absorbed": leech_absorbed,
                    "reflected_damage": reflected_this_hit,
                    "negated_by_light_wave": negated_by_light_wave,
                    "damage": damage,
                    "poison": poison_result,
                    "radiation": radiation_result,
                    "special_note": special_note,
                    "flavor_line": "",
                    "mechanics_line": mechanics_line,
                    "log_line": line,
                    **mental_extra,
                }
            )
            narration_meta.append(
                {
                    "monster": label,
                    "attack_name": atk_name,
                    "flavor_kind": "psychic" if atk_type == "mental" else flavor_kind,
                    "hit": hit,
                    "damage": damage,
                    "raw_damage": raw_damage,
                    "carapace_halved": carapace_halved,
                    "armor_energy_absorbed": armor_energy_absorbed,
                    "force_field_absorbed": ff_absorbed,
                    "remaining_force_field_hp": ff_left_after,
                    "force_field_broken": ff_broken,
                    "negated_by_light_wave": negated_by_light_wave,
                    "reflected_damage": reflected_this_hit,
                    "mechanics_line": mechanics_line,
                    "log_line": line,
                }
            )

        # Decrement tear gas turns after monster's turn
        if m_tg > 0:
            m_tg -= 1
            pending_condition_specs.append(
                {
                    "event_kind": "tear_gas_cloud",
                    "actor": target_label,
                    "target": label,
                    "source": "Tear Gas",
                    "amount": 2,
                    "remaining": 0,
                    "turns": m_tg,
                    "tone": "info",
                    "mechanics": f"{label} suffers -2 aim in Tear Gas ({m_tg} turn(s) remaining).",
                }
            )

        monsters_status.append(
            {
                "index": m_idx,
                "hp": m_hp,
                "stunned_turns": m_stun,
                "tear_gas_turns": m_tg,
                "reflected_damage": m_reflected,
            }
        )

    # Apply damage & end-of-round ticks (Hemophilia bleeding & Regeneration)
    new_character_hp = 0 if hazard_death else (character_hp - total_damage)
    if new_character_hp > 0 and not hazard_death:
        if bleeding_now:
            new_character_hp = max(0, new_character_hp - 1)
            pending_condition_specs.append(
                {
                    "event_kind": "bleeding_tick",
                    "actor": target_label,
                    "target": target_label,
                    "source": "Hemophilia",
                    "amount": 1,
                    "remaining": new_character_hp,
                    "turns": 0,
                    "tone": "danger",
                    "mechanics": f"Hemophilia bleeding: -1 HP (HP -> {new_character_hp}).",
                }
            )
        if new_character_hp > 0 and eff_regen > 0:
            cap_hp = int(character_max_hp) if character_max_hp is not None else max(character_hp, new_character_hp)
            if new_character_hp < cap_hp:
                healed_amt = min(eff_regen, cap_hp - new_character_hp)
                new_character_hp += healed_amt
                pending_condition_specs.append(
                    {
                        "event_kind": "regeneration_tick",
                        "actor": target_label,
                        "target": target_label,
                        "source": "Regeneration",
                        "amount": healed_amt,
                        "remaining": new_character_hp,
                        "turns": 0,
                        "tone": "ok",
                        "mechanics": f"Regeneration heals +{healed_amt} HP (HP -> {new_character_hp}/{cap_hp}).",
                    }
                )

    character_defeated = new_character_hp <= 0 or hazard_death
    paralysis_turns = roll_dice(1, 6, rng=generator) if character_paralyzed else 0

    # Generate all narration strictly AFTER mechanical dice rolls so seeded
    # mechanical comparisons (e.g. normal vs Total Carapace) stay 100% in lockstep.
    flavor_rng = random.Random(generator.getrandbits(32))
    if fearless_held_firm:
        log_entries.append(
            {
                "tone": "warn",
                "flavor": f"{creature['name']} shows no fear and presses the attack relentlessly!",
                "mechanics": morale["note"],
                "text": morale["note"],
            }
        )
    elif morale_retreated is False:
        morale_flavor = narrate_monster_morale(
            creature_name=creature["name"],
            retreated=False,
            rng=flavor_rng,
        )
        log_entries.append(
            {
                "tone": "warn",
                "flavor": morale_flavor,
                "mechanics": morale["note"],
                "text": morale["note"],
            }
        )

    for atk_entry, meta in zip(attacks, narration_meta, strict=True):
        if meta.get("is_companion"):
            if meta.get("companion_immunity"):
                flavor_line = narrate_companion_immunity(
                    meta["companion_name"],
                    meta["monster"],
                    meta["companion_immunity"],
                    rng=flavor_rng,
                )
                tone = "info"
            elif not meta["hit"]:
                flavor_line = narrate_monster_attack(
                    monster=meta["monster"],
                    attack_name=meta["attack_name"],
                    flavor_kind=meta["flavor_kind"],
                    target=meta["companion_name"],
                    hit=False,
                    rng=flavor_rng,
                )
                tone = "miss"
            else:
                flavor_line = narrate_companion_damaged(
                    meta["companion_name"],
                    meta["monster"],
                    meta["attack_name"],
                    meta["damage"],
                    screen_absorbed=meta["screen_absorbed"],
                    screen_left=meta["screen_left"],
                    hp_left=meta["hp_left"],
                    degraded_tier=meta["degraded_tier"],
                    destroyed=meta["destroyed"],
                    rng=flavor_rng,
                )
                if meta.get("poison_immune") and not meta["destroyed"]:
                    imm_line = narrate_companion_immunity(
                        meta["companion_name"],
                        meta["monster"],
                        "poison",
                        rng=flavor_rng,
                    )
                    flavor_line = f"{flavor_line} {imm_line}"
                if meta["destroyed"]:
                    tone = "danger"
                elif meta["screen_absorbed"] > 0 and meta["damage"] <= 0:
                    tone = "info"
                else:
                    tone = "warn"
        elif meta["negated_by_light_wave"]:
            flavor_line = f"{target_label}'s Light Wave Manipulation bends {meta['monster']}'s {meta['attack_name']} harmlessly into empty air!"
            tone = "info"
        elif meta["reflected_damage"] > 0:
            flavor_line = f"{target_label} reflects {meta['monster']}'s {meta['attack_name']} right back for {meta['reflected_damage']} damage!"
            tone = "ok"
        elif meta.get("armor_energy_absorbed", 0) > 0 and meta["damage"] == 0 and meta["force_field_absorbed"] == 0:
            flavor_line = (
                f"{target_label}'s Powered Armor field absorbs all {meta['armor_energy_absorbed']} "
                f"energy damage from {meta['monster']}'s {meta['attack_name']}!"
            )
            tone = "info"
        else:
            flavor_line = narrate_monster_attack(
                monster=meta["monster"],
                attack_name=meta["attack_name"],
                flavor_kind=meta["flavor_kind"],
                target=target_label,
                hit=meta["hit"],
                damage=meta["damage"],
                raw_damage=meta["raw_damage"],
                carapace_halved=meta["carapace_halved"],
                force_field_absorbed=meta["force_field_absorbed"],
                remaining_force_field_hp=meta["remaining_force_field_hp"],
                force_field_broken=meta["force_field_broken"],
                rng=flavor_rng,
            )
            if meta.get("armor_energy_absorbed", 0) > 0:
                flavor_line = (
                    f"{flavor_line} Powered Armor field absorbs {meta['armor_energy_absorbed']} energy damage."
                )
            if not meta["hit"]:
                tone = "miss"
            elif (meta["force_field_absorbed"] > 0 or meta.get("armor_energy_absorbed", 0) > 0) and meta["damage"] == 0:
                tone = "info"
            else:
                tone = "danger"
        atk_entry["flavor_line"] = flavor_line
        log_entries.append(
            {
                "tone": tone,
                "flavor": flavor_line,
                "mechanics": meta["mechanics_line"],
                "text": meta["log_line"],
            }
        )

    for spec_ev in pending_condition_specs:
        ev_flavor = narrate_condition_event(
            event_kind=spec_ev["event_kind"],
            actor=spec_ev["actor"],
            target=spec_ev["target"],
            source=spec_ev["source"],
            amount=spec_ev["amount"],
            remaining=spec_ev["remaining"],
            turns=spec_ev["turns"],
            rng=flavor_rng,
        )
        condition_events.append(ev_flavor)
        log_lines.append(ev_flavor)
        log_entries.append(
            {
                "tone": spec_ev["tone"],
                "flavor": ev_flavor,
                "mechanics": spec_ev["mechanics"],
                "text": ev_flavor,
            }
        )

    final_range_band = (
        monster_range_info["new_band"]
        if (any_monster_moved and monster_range_info["new_band"] is not None)
        else range_band
    )
    monster_range_note = (
        monster_range_info["note"]
        if (any_monster_moved and monster_range_info["note"])
        else None
    )
    if monster_range_note:
        log_lines.append(monster_range_note)
        log_entries.append(
            {
                "tone": "info",
                "flavor": monster_range_note,
                "mechanics": monster_range_note,
                "text": monster_range_note,
            }
        )

    return {
        "creature_slug": creature["slug"],
        "creature_name": creature["name"],
        "morale": morale,
        "attacks": attacks,
        "total_damage": total_damage,
        "armor_energy_absorbed": total_armor_energy_absorbed,
        "remaining_energy_absorption": remaining_energy_absorption,
        "energy_absorption_per_turn": max_energy_absorption,
        "force_field_absorbed": total_ff_absorbed,
        "remaining_force_field_hp": remaining_ff,
        "absorption_absorbed": total_abs_absorbed,
        "remaining_absorption_hp": remaining_abs,
        "leeched_absorbed": total_leech_absorbed,
        "remaining_leeched_hp": remaining_leech,
        "previous_character_hp": character_hp,
        "new_character_hp": new_character_hp,
        "character_defeated": character_defeated,
        "hazard_death": hazard_death,
        "character_paralyzed": character_paralyzed,
        "paralysis_turns": paralysis_turns,
        "character_bleeding": bleeding_now,
        "carapace_active": has_total_carapace_defense,
        "condition_events": condition_events,
        "monsters_status": monsters_status,
        "companion_robot": comp_state,
        "companion_destroyed": companion_destroyed,
        "range_band": final_range_band,
        "monster_range_note": monster_range_note,
        "log_lines": log_lines,
        "log_entries": log_entries,
    }


def resolve_paralysis_recovery(
    character_name: str,
    character_cn: int,
    turns_remaining: int,
    melee_round: int = 1,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Roll a per-round Constitution recovery check (1d20 <= CN) for a paralyzed explorer."""
    generator = rng if rng is not None else random.Random()
    safe_cn = _clamp(character_cn, 3, 18)
    safe_turns = max(1, int(turns_remaining))
    safe_round = max(1, int(melee_round))
    actor = (character_name or "Explorer").strip() or "Explorer"

    roll = roll_dice(1, 20, rng=generator)
    next_turns = max(0, safe_turns - 1)
    recovered_by_roll = roll <= safe_cn
    recovered = recovered_by_roll or next_turns <= 0
    final_turns = 0 if recovered else next_turns

    if recovered_by_roll:
        mechanics_line = (
            f"Paralysis Recovery (R{safe_round}, 1d20 vs CN {safe_cn}): "
            f"rolled {roll} <= {safe_cn} -> RECOVERED! Explorer can act again."
        )
        log_line = f"{actor} breaks free from paralysis (rolled {roll} vs CN {safe_cn})!"
    elif recovered:
        mechanics_line = (
            f"Paralysis Recovery (R{safe_round}, 1d20 vs CN {safe_cn}): "
            f"rolled {roll} > {safe_cn}, venom duration expired -> RECOVERED!"
        )
        log_line = f"{actor}'s paralysis wears off as the venom fades (rolled {roll} vs CN {safe_cn})!"
    else:
        mechanics_line = (
            f"Paralysis Recovery (R{safe_round}, 1d20 vs CN {safe_cn}): "
            f"rolled {roll} > {safe_cn} -> STILL PARALYZED ({final_turns} turn(s) remaining; cannot attack)."
        )
        log_line = (
            f"{actor} remains paralyzed (rolled {roll} vs CN {safe_cn}; "
            f"{final_turns} turn(s) left, cannot attack)."
        )

    flavor_rng = random.Random(generator.getrandbits(32))
    flavor_line = narrate_paralysis_recovery(
        actor=actor,
        recovered=recovered,
        turns_remaining=final_turns,
        rng=flavor_rng,
    )

    return {
        "recovered": recovered,
        "recovered_by_roll": recovered_by_roll,
        "roll": roll,
        "constitution": safe_cn,
        "previous_turns": safe_turns,
        "turns_remaining": final_turns,
        "melee_round": safe_round,
        "flavor_line": flavor_line,
        "mechanics_line": mechanics_line,
        "log_line": log_line,
    }


def resolve_incapacitated_turn(
    character_name: str = "Explorer",
    turns_remaining: int = 1,
    melee_round: int = 1,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Advance one turn of Death Field / shock incapacitation and report recovery."""
    generator = rng if rng is not None else random.Random()
    prev_turns = max(1, int(turns_remaining))
    next_turns = max(0, prev_turns - 1)
    recovered = next_turns == 0
    safe_round = max(1, int(melee_round))
    actor = (character_name or "Explorer").strip() or "Explorer"

    event_kind = "incapacitated_recovered" if recovered else "incapacitated_turn"
    flavor_line = narrate_condition_event(
        event_kind=event_kind,
        actor=actor,
        turns=next_turns,
        rng=generator,
    )
    if recovered:
        mechanics_line = f"Incapacitation ended (R{safe_round}): {actor} recovers and can act again."
        log_line = f"{actor} recovers from incapacitation and rejoins the fight!"
    else:
        mechanics_line = (
            f"Incapacitated (R{safe_round}): {actor} cannot act ({next_turns} turn(s) remaining)."
        )
        log_line = f"{actor} remains incapacitated ({next_turns} turn(s) left)."

    return {
        "previous_turns": prev_turns,
        "turns_remaining": next_turns,
        "recovered": recovered,
        "melee_round": safe_round,
        "log": log_line,
        "summary": mechanics_line,
        "flavor_line": flavor_line,
        "mechanics_line": mechanics_line,
        "log_line": log_line,
    }


def _decrement_inventory_index(character: CharacterSheet, inventory_index: int) -> CharacterSheet:
    new_inv = []
    for idx, item in enumerate(character.inventory):
        if idx == inventory_index:
            remaining = item.quantity - 1
            if remaining > 0:
                new_inv.append(item.model_copy(update={"quantity": remaining}))
        else:
            new_inv.append(item)
    return character.model_copy(
        update={
            "inventory": new_inv,
            "inventory_revision": character.inventory_revision + 1,
        }
    )


def resolve_inventory_item_use(
    data: GameData,
    character: CharacterSheet,
    inventory_index: int | None = None,
    *,
    item_uid: str | None = None,
    expected_revision: int | None = None,
    target_ac: int = 10,
    target_hp: int = 10,
    target_cn: int = 10,
    melee_round: int = 1,
    ps_bonus: int = 0,
    dx_bonus: int = 0,
    target_immunities: list[str] | None = None,
    target_name: str = "the target",
    living_monsters: list[dict[str, Any]] | None = None,
    active_conditions: list[str] | None = None,
    target_energy_screen_hp: int = 0,
    current_combat_hp: int | None = None,
    check_malfunction: bool = False,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Use a combat-usable item from a character's inventory (throwables, medical items, devices, equip)."""
    resolved_idx = resolve_inventory_target(
        character,
        inventory_index=inventory_index,
        item_uid=item_uid,
        expected_revision=expected_revision,
    )

    usable_list = get_usable_combat_inventory(character, data)
    matched = next(
        (
            u
            for u in usable_list
            if u["inventory_index"] == resolved_idx
            or resolved_idx in (u.get("stacked_indices") or [])
        ),
        None,
    )
    if matched is None:
        raw_name = character.inventory[resolved_idx].name
        raise ValueError(f"Inventory item '{raw_name}' at index {resolved_idx} is not usable in combat.")

    generator = rng if rng is not None else random.Random()
    actor_name = character.name or "Character"
    inv_item = character.inventory[resolved_idx]
    usable_type = str(matched["usable_type"])
    action_type = str(matched.get("action_type", usable_type))
    display_name = str(matched["display_name"])
    catalog_id = str(matched["catalog_id"])
    safe_cn = _clamp(target_cn, 3, 18)
    safe_screen_hp = max(0, int(target_energy_screen_hp or 0))
    base_hp = (
        max(0, min(character.max_hp, int(current_combat_hp)))
        if current_combat_hp is not None
        else character.current_hp
    )

    condition_label, condition_chance = parse_condition_from_notes(inv_item.notes)
    mal_roll: int | None = None
    if check_malfunction and condition_chance is not None and condition_chance < 100:
        mal_roll = roll_dice(1, 100, rng=generator)
        if mal_roll > condition_chance:
            consumable_actions = {"throw", "throw_aoe", "heal", "cure", "buff"}
            if action_type in consumable_actions:
                updated_char = _decrement_inventory_index(character, resolved_idx)
                summary_detail = "Consumable dud expended."
            else:
                updated_char = character
                summary_detail = "Device fizzles for this turn (not destroyed)."

            mal_log = (
                f"{actor_name}'s {inv_item.name} ({condition_label}, {condition_chance}%) "
                f"sputters and malfunctions! (d100={mal_roll} > {condition_chance}%)"
            )
            mal_summary = (
                f"Malfunction ({condition_label}, {condition_chance}%): "
                f"d100={mal_roll} > {condition_chance}%. {summary_detail}"
            )
            recomputed_usable = get_usable_combat_inventory(updated_char, data)
            mal_payload = {
                "usable_type": usable_type,
                "action_type": action_type,
                "item_name": display_name,
                "inventory_name": matched["inventory_name"],
                "catalog_id": catalog_id,
                "malfunctioned": True,
                "malfunction_roll": mal_roll,
                "condition_chance": condition_chance,
                "condition_label": condition_label,
                "hit": False,
                "damage": 0,
                "screen_absorbed": 0,
                "target_new_energy_screen_hp": safe_screen_hp,
                "action_result": {
                    "malfunctioned": True,
                    "malfunction_roll": mal_roll,
                    "condition_chance": condition_chance,
                    "condition_label": condition_label,
                    "hit": False,
                    "damage": 0,
                },
                "affected_monsters": [],
                "target_stunned_turns": 0,
                "target_tear_gas_turns": 0,
                "cured_conditions": [],
                "buff_applied": {},
                "force_field_hp_gained": 0,
                "healed_hp": 0,
                "new_character_hp": base_hp,
                "new_combat_hp": base_hp,
                "current_hp": base_hp,
                "log": mal_log,
                "summary": mal_summary,
                "flavor_line": mal_log,
                "mechanics_line": mal_summary,
                "log_line": mal_log,
                "character": updated_char.model_dump(mode="json"),
                "usable_inventory": recomputed_usable,
            }
            return mal_payload, updated_char

    is_equip_path = usable_type in ("equip_weapon", "equip_armor") or (
        usable_type == "defensive_device" and catalog_id == "shield"
    )
    is_reload_path = usable_type in ("reload_cell", "reload_ammo")
    if is_equip_path:
        equip_subject = character
        if not inv_item.catalog_id and catalog_id:
            patched_inv = list(character.inventory)
            patched_inv[resolved_idx] = inv_item.model_copy(
                update={"catalog_id": catalog_id}
            )
            equip_subject = character.model_copy(update={"inventory": patched_inv})
        updated_char = character
    elif is_reload_path:
        equip_subject = character
        updated_char = character
    else:
        equip_subject = character
        updated_char = _decrement_inventory_index(character, resolved_idx)
    action_result: dict[str, Any] = {}
    affected_monsters: list[dict[str, Any]] = []
    screen_absorbed = 0
    target_new_energy_screen_hp = safe_screen_hp
    target_stunned_turns = 0
    target_tear_gas_turns = 0
    cured_conditions: list[str] = []
    buff_applied: dict[str, Any] = {}
    force_field_hp_gained = 0
    healed_hp = 0
    new_character_hp = base_hp

    rule = get_artifact_combat_rule(catalog_id) or get_common_gear_combat_rule(catalog_id)

    if usable_type == "throwable":
        is_special_payload = bool(
            rule
            and (
                rule.get("mutation_bomb")
                or int(rule.get("tear_gas_turns", 0)) > 0
                or int(rule.get("stun_turns", 0)) > 0
                or rule.get("poison_intensity") is not None
                or rule.get("poison_random")
                or rule.get("radiation_intensity") is not None
                or rule.get("negation_effect")
                or rule.get("instant_kill")
            )
        )
        is_aoe_rule = bool(
            rule
            and (
                rule.get("combat_role") == "throwable_aoe"
                or int(rule.get("aoe_max_targets", 1)) > 1
            )
        )

        if rule is not None and (is_special_payload or (is_aoe_rule and living_monsters)):
            max_targets = (
                4
                if rule.get("mutation_bomb")
                else max(1, int(rule.get("aoe_max_targets", 3)))
            )
            if living_monsters:
                targets = [
                    m
                    for m in living_monsters
                    if m.get("alive", True)
                    and int(m.get("current_hp", m.get("hp", m.get("max_hp", 1)))) > 0
                ][:max_targets]
            else:
                targets = [
                    {
                        "index": 1,
                        "current_hp": target_hp,
                        "energy_screen_hp": safe_screen_hp,
                        "alive": True,
                    }
                ]

            total_aoe_dmg = 0
            total_aoe_screen_abs = 0
            all_rolls: list[int] = []
            for idx, m in enumerate(targets, start=1):
                m_idx = int(m.get("index", idx))
                m_hp = int(m.get("current_hp", m.get("hp", m.get("max_hp", 10))))
                m_screen = max(0, int(m.get("energy_screen_hp", 0) or 0))
                m_dmg = 0
                m_stun = 0
                m_tg = 0
                m_killed = False

                if rule.get("mutation_bomb"):
                    mut_roll = parse_and_roll("2d6", rng=generator)
                    m_dmg = max(1, mut_roll.total)
                    all_rolls.extend(mut_roll.rolls)
                    m_stun = 2
                else:
                    if rule.get("instant_kill"):
                        if rule.get("damage_dice"):
                            d_roll = parse_and_roll(str(rule["damage_dice"]), rng=generator)
                            m_dmg = max(1, d_roll.total)
                            all_rolls.extend(d_roll.rolls)
                        else:
                            m_dmg = m_hp if m_screen == 0 else 0
                        m_killed = True
                    elif rule.get("damage_dice"):
                        d_roll = parse_and_roll(str(rule["damage_dice"]), rng=generator)
                        m_dmg = max(1, d_roll.total)
                        all_rolls.extend(d_roll.rolls)

                    if rule.get("poison_intensity") is not None or rule.get("poison_random"):
                        p_int = (
                            int(rule["poison_intensity"])
                            if rule.get("poison_intensity") is not None
                            else roll_dice(3, 6, rng=generator)
                        )
                        p_res = resolve_poison(data, intensity=p_int, constitution=safe_cn, rng=generator)
                        if p_res.get("is_death"):
                            m_dmg = m_hp
                            m_killed = True
                        elif p_res.get("damage_total"):
                            m_dmg += int(p_res["damage_total"])
                            all_rolls.extend(p_res.get("damage_rolls", []))

                    if rule.get("radiation_intensity") is not None:
                        r_int = int(rule["radiation_intensity"])
                        r_res = resolve_radiation(
                            data,
                            intensity=r_int,
                            constitution=safe_cn,
                            roll_mutation_on_m=False,
                            rng=generator,
                        )
                        if r_res.get("is_death"):
                            m_dmg = m_hp
                            m_killed = True
                        elif r_res.get("damage_total"):
                            m_dmg += int(r_res["damage_total"])
                            all_rolls.extend(r_res.get("damage_rolls", []))

                    m_stun = int(rule.get("stun_turns", 0))
                    if rule.get("negation_effect") and m_stun == 0:
                        m_stun = 2
                    m_tg = int(rule.get("tear_gas_turns", 0))

                if rule.get("negation_effect") and m_screen > 0 and m_dmg == 0 and not m_killed:
                    m_scr_abs = m_screen - (m_screen // 2)
                    m_new_scr = m_screen // 2
                    m_new_hp = m_hp
                    m_defeated = m_new_hp <= 0
                else:
                    m_scr_abs, m_new_scr, m_new_hp, m_defeated = _apply_energy_screen(
                        m_dmg, m_hp, m_screen, instant_kill=m_killed
                    )
                total_aoe_dmg += m_dmg
                total_aoe_screen_abs += m_scr_abs
                target_stunned_turns = max(target_stunned_turns, m_stun)
                target_tear_gas_turns = max(target_tear_gas_turns, m_tg)
                affected_monsters.append(
                    {
                        "index": m_idx,
                        "new_hp": m_new_hp,
                        "damage": m_dmg,
                        "screen_absorbed": m_scr_abs,
                        "new_energy_screen_hp": m_new_scr,
                        "defeated": m_defeated,
                        "stunned_turns": m_stun,
                        "tear_gas_turns": m_tg,
                    }
                )

            primary_new_hp = affected_monsters[0]["new_hp"] if affected_monsters else target_hp
            primary_defeated = all(a["defeated"] for a in affected_monsters) if affected_monsters else False
            screen_absorbed = total_aoe_screen_abs
            target_new_energy_screen_hp = (
                affected_monsters[0]["new_energy_screen_hp"] if affected_monsters else safe_screen_hp
            )
            effects_desc: list[str] = []
            if total_aoe_dmg > 0:
                effects_desc.append(f"{total_aoe_dmg} total dmg")
            if screen_absorbed > 0:
                effects_desc.append(f"{screen_absorbed} absorbed by Energy Screen")
            if target_stunned_turns > 0:
                effects_desc.append(f"stuns {target_stunned_turns} turn(s)")
            if target_tear_gas_turns > 0:
                effects_desc.append(f"tear gas -2 aim ({target_tear_gas_turns} turns)")
            if rule.get("negation_effect"):
                effects_desc.append("EMP/negation pulse")
            eff_str = ", ".join(effects_desc) or rule["summary"]

            action_result = {
                "weapon_id": catalog_id,
                "weapon_name": display_name,
                "hit": True,
                "damage": total_aoe_dmg,
                "screen_absorbed": screen_absorbed,
                "target_new_energy_screen_hp": target_new_energy_screen_hp,
                "damage_rolls": all_rolls,
                "new_target_hp": primary_new_hp,
                "target_defeated": primary_defeated,
                "affected_monsters": affected_monsters,
                "target_stunned_turns": target_stunned_turns,
                "target_tear_gas_turns": target_tear_gas_turns,
            }
            flavor_rng = random.Random(generator.getrandbits(32))
            narr_type = (
                "mutation_bomb"
                if rule.get("mutation_bomb")
                else ("aoe_bomb" if max_targets > 1 else "throwable")
            )
            flavor_line = narrate_inventory_use(
                actor=actor_name,
                item_name=display_name,
                usable_type=narr_type,
                target=target_name,
                rng=flavor_rng,
            )
            mechanics_line = f"{display_name} affects {len(affected_monsters)} foe(s): {eff_str}."
            log_line = f"{actor_name} throws {display_name} -> {mechanics_line}"
        else:
            weapon_dict = matched["weapon"]
            if not weapon_dict:
                raise ValueError(f"Throwable item '{display_name}' lacks weapon definition.")
            throw_weapon = EquippedWeapon.model_validate(weapon_dict)
            action_result = resolve_player_weapon_attack(
                data,
                character=character,
                weapon=throw_weapon,
                target_ac=target_ac,
                target_hp=target_hp,
                melee_round=melee_round,
                ps_bonus=ps_bonus,
                dx_bonus=dx_bonus,
                target_immunities=target_immunities,
                target_name=target_name,
                target_cn=safe_cn,
                target_energy_screen_hp=safe_screen_hp,
                rng=generator,
            )
            screen_absorbed = int(action_result.get("screen_absorbed", 0))
            target_new_energy_screen_hp = int(action_result.get("target_new_energy_screen_hp", safe_screen_hp))
            target_stunned_turns = int(action_result.get("target_stunned_turns", 0))
            flavor_line = action_result["flavor_line"]
            mechanics_line = action_result["mechanics_line"]
            log_line = action_result["log_line"]

    elif usable_type == "medi_kit":
        healing_subject = character.model_copy(update={"current_hp": base_hp})
        action_result = heal_character(
            healing_subject, mode="medi_kit", rng=generator, referee_override=True
        )
        healed_hp = int(action_result["healed"])
        new_character_hp = int(action_result["current_hp"])
        updated_char = updated_char.model_copy(update={"current_hp": new_character_hp})
        flavor_rng = random.Random(generator.getrandbits(32))
        flavor_line = narrate_inventory_use(
            actor=actor_name,
            item_name=display_name,
            usable_type="medi_kit",
            healed=healed_hp,
            rng=flavor_rng,
        )
        mechanics_line = str(action_result["note"])
        log_line = f"{actor_name} uses {display_name} from pack -> {mechanics_line}"

    elif usable_type == "medical_heal":
        heal_expr = str(rule.get("heal_dice") or "1d10") if rule else "1d10"
        rolled = parse_and_roll(heal_expr, rng=generator)
        new_character_hp = min(character.max_hp, base_hp + rolled.total)
        healed_hp = min(character.max_hp - base_hp, rolled.total)
        updated_char = updated_char.model_copy(update={"current_hp": new_character_hp})
        action_result = {
            "mode": catalog_id,
            "heal_dice": heal_expr,
            "rolls": list(rolled.rolls),
            "rolled_total": rolled.total,
            "healed": healed_hp,
            "previous_hp": base_hp,
            "current_hp": new_character_hp,
            "max_hp": character.max_hp,
        }
        flavor_rng = random.Random(generator.getrandbits(32))
        narr_key = "accelera_dose" if "accelera" in catalog_id else "medi_kit"
        flavor_line = narrate_inventory_use(
            actor=actor_name,
            item_name=display_name,
            usable_type=narr_key,
            healed=healed_hp,
            rng=flavor_rng,
        )
        mechanics_line = (
            f"{display_name} ({heal_expr} {list(rolled.rolls)} = {rolled.total}): "
            f"healed +{healed_hp} HP ({base_hp} -> {new_character_hp}/{character.max_hp})."
        )
        log_line = f"{actor_name} uses {display_name} from pack -> {mechanics_line}"

    elif usable_type == "stim_dose":
        action_result = heal_character(
            character, mode="stim_dose", rng=generator, referee_override=True
        )
        buff_applied = {
            "ps_bonus": int(action_result.get("ps_bonus", 3)),
            "dx_bonus": int(action_result.get("dx_bonus", 1)),
        }
        flavor_rng = random.Random(generator.getrandbits(32))
        flavor_line = narrate_inventory_use(
            actor=actor_name,
            item_name=display_name,
            usable_type="stim_dose",
            rng=flavor_rng,
        )
        mechanics_line = str(action_result["note"])
        log_line = f"{actor_name} injects {display_name} from pack -> {mechanics_line}"

    elif usable_type == "medical_cure":
        cured_conditions = list(rule.get("cures_conditions", [])) if rule else []
        if rule and rule.get("radiation_immune"):
            buff_applied["anti_radiation"] = True
        action_result = {
            "catalog_id": catalog_id,
            "cured_conditions": cured_conditions,
            "buff_applied": dict(buff_applied),
            "active_conditions_before": list(active_conditions or []),
        }
        flavor_rng = random.Random(generator.getrandbits(32))
        narr_key = "anti_radiation_serum" if "radiation" in catalog_id else "cur_in_dose"
        flavor_line = narrate_inventory_use(
            actor=actor_name,
            item_name=display_name,
            usable_type=narr_key,
            rng=flavor_rng,
        )
        parts: list[str] = []
        if cured_conditions:
            parts.append(f"cures {', '.join(cured_conditions)}")
        if buff_applied.get("anti_radiation"):
            parts.append("grants radiation immunity")
        mechanics_line = f"{display_name}: {'; '.join(parts) or 'conditions cleared'}."
        log_line = f"{actor_name} uses {display_name} from pack -> {mechanics_line}"

    elif usable_type == "medical_buff":
        if rule:
            if int(rule.get("damage_reduction", 0)) > 0:
                buff_applied["pain_reducer"] = True
                buff_applied["damage_reduction"] = int(rule["damage_reduction"])
            if int(rule.get("ms_bonus", 0)) > 0:
                buff_applied["mind_booster"] = True
                buff_applied["ms_bonus"] = int(rule["ms_bonus"])
            if int(rule.get("ps_bonus", 0)) > 0:
                buff_applied["ps_bonus"] = int(rule["ps_bonus"])
            if int(rule.get("dx_bonus", 0)) > 0:
                buff_applied["dx_bonus"] = int(rule["dx_bonus"])
            if rule.get("radiation_immune"):
                buff_applied["anti_radiation"] = True
        action_result = {
            "catalog_id": catalog_id,
            "buff_applied": dict(buff_applied),
        }
        flavor_rng = random.Random(generator.getrandbits(32))
        if "pain" in catalog_id:
            narr_key = "pain_reducer"
        elif "mind" in catalog_id:
            narr_key = "mind_booster"
        else:
            narr_key = "stim_dose"
        flavor_line = narrate_inventory_use(
            actor=actor_name,
            item_name=display_name,
            usable_type=narr_key,
            rng=flavor_rng,
        )
        mechanics_line = f"{display_name} activated: {rule['summary'] if rule else buff_applied}."
        log_line = f"{actor_name} uses {display_name} from pack -> {mechanics_line}"

    elif usable_type == "defensive_device":
        if rule and rule.get("barrier_dice"):
            b_roll = parse_and_roll(str(rule["barrier_dice"]), rng=generator)
            force_field_hp_gained = b_roll.total
            action_result = {
                "catalog_id": catalog_id,
                "barrier_dice": rule["barrier_dice"],
                "rolls": list(b_roll.rolls),
                "force_field_hp_gained": force_field_hp_gained,
            }
            flavor_rng = random.Random(generator.getrandbits(32))
            flavor_line = narrate_inventory_use(
                actor=actor_name,
                item_name=display_name,
                usable_type="portent",
                rng=flavor_rng,
            )
            mechanics_line = (
                f"{display_name} projects a {force_field_hp_gained} HP Force Field "
                f"({rule['barrier_dice']}: {list(b_roll.rolls)})."
            )
            log_line = f"{actor_name} activates {display_name} -> {mechanics_line}"
        elif rule and float(rule.get("energy_damage_reduction", 0.0)) > 0.0:
            buff_applied = {
                "energy_cloak": True,
                "energy_damage_reduction": float(rule["energy_damage_reduction"]),
            }
            action_result = {
                "catalog_id": catalog_id,
                "buff_applied": dict(buff_applied),
            }
            flavor_rng = random.Random(generator.getrandbits(32))
            flavor_line = narrate_inventory_use(
                actor=actor_name,
                item_name=display_name,
                usable_type="energy_cloak",
                rng=flavor_rng,
            )
            mechanics_line = f"{display_name} activated: halves incoming energy/laser/radiation damage."
            log_line = f"{actor_name} activates {display_name} -> {mechanics_line}"
        elif catalog_id == "shield":
            equip_res, updated_char = equip_inventory_item_on_character(
                equip_subject,
                data,
                inventory_index=resolved_idx,
            )
            stowed_prev = equip_res.get("stowed_previous")
            action_result = {
                "action": "equip_shield",
                "equipped_shield": updated_char.equipped_shield,
                "armor_class": updated_char.armor_class,
                "stowed_previous": stowed_prev,
            }
            flavor_line = narrate_inventory_use(
                actor=actor_name,
                item_name=display_name,
                usable_type="equip_armor",
                rng=generator,
            )
            stowed_suffix = f" (stowed {stowed_prev})" if stowed_prev else ""
            mechanics_line = f"Equipped Shield -> Effective AC {updated_char.armor_class}{stowed_suffix}."
            log_line = f"{actor_name} readies {display_name} from pack (AC {updated_char.armor_class}){stowed_suffix}."
        else:
            action_result = {"catalog_id": catalog_id}
            flavor_line = narrate_inventory_use(
                actor=actor_name,
                item_name=display_name,
                usable_type="equip_armor",
                rng=generator,
            )
            mechanics_line = f"Activated {display_name}."
            log_line = f"{actor_name} activates {display_name}."

    elif usable_type == "equip_weapon":
        equip_res, updated_char = equip_inventory_item_on_character(
            equip_subject,
            data,
            inventory_index=resolved_idx,
        )
        stowed_prev = equip_res.get("stowed_previous")
        equipped_w = next(
            (w for w in updated_char.equipped_weapons if w.id == catalog_id),
            None,
        )
        action_result = {
            "action": "equip_weapon",
            "catalog_id": catalog_id,
            "equipped_weapon": equipped_w.model_dump(mode="json") if equipped_w else None,
            "stowed_previous": stowed_prev,
        }
        flavor_line = narrate_inventory_use(
            actor=actor_name,
            item_name=display_name,
            usable_type="equip_weapon",
            rng=generator,
        )
        stowed_suffix = f" (stowed {stowed_prev})" if stowed_prev else ""
        mechanics_line = f"Equipped {display_name} ({matched['summary']}){stowed_suffix}."
        log_line = f"{actor_name} quick-equips {display_name} from pack ({matched['summary']}){stowed_suffix}."

    elif usable_type == "equip_armor":
        equip_res, updated_char = equip_inventory_item_on_character(
            equip_subject,
            data,
            inventory_index=resolved_idx,
        )
        stowed_prev = equip_res.get("stowed_previous")
        action_result = {
            "action": "equip_armor",
            "catalog_id": catalog_id,
            "equipped_armor": (
                updated_char.equipped_armor.model_dump(mode="json")
                if updated_char.equipped_armor is not None
                else None
            ),
            "armor_class": updated_char.armor_class,
            "stowed_previous": stowed_prev,
        }
        flavor_line = narrate_inventory_use(
            actor=actor_name,
            item_name=display_name,
            usable_type="equip_armor",
            rng=generator,
        )
        stowed_suffix = f" (stowed {stowed_prev})" if stowed_prev else ""
        mechanics_line = f"Equipped {display_name} -> Effective AC {updated_char.armor_class}{stowed_suffix}."
        log_line = f"{actor_name} quick-equips {display_name} from pack (AC {updated_char.armor_class}){stowed_suffix}."

    elif usable_type in ("reload_cell", "reload_ammo"):
        expect_cell = usable_type == "reload_cell"
        target_w_idx = next(
            (
                i
                for i, w in enumerate(character.equipped_weapons)
                if bool(w.is_powered) == expect_cell
                and w.max_shots is not None
                and int(w.max_shots) > 0
                and w.shots_remaining is not None
                and int(w.shots_remaining) < int(w.max_shots)
            ),
            None,
        )
        if target_w_idx is None:
            kind_label = "powered" if expect_cell else "unpowered"
            raise ValueError(f"No depleted {kind_label} equipped weapon available to reload.")
        target_w = character.equipped_weapons[target_w_idx]
        shots_before = int(target_w.shots_remaining or 0)
        max_shots = int(target_w.max_shots or 0)
        _, reusable_cell = is_energy_cell_item(inv_item.name) if expect_cell else (False, False)
        if reusable_cell:
            consumed_item = None
            updated_char = character.model_copy(
                update={"inventory_revision": int(character.inventory_revision) + 1}
            )
        else:
            consumed_item = inv_item.name
            updated_char = _decrement_inventory_index(character, resolved_idx)
        new_weapons = list(updated_char.equipped_weapons)
        new_weapons[target_w_idx] = target_w.model_copy(update={"shots_remaining": max_shots})
        updated_char = updated_char.model_copy(update={"equipped_weapons": new_weapons})
        action_result = {
            "reloaded": True,
            "target_kind": "weapon",
            "target_name": target_w.name,
            "weapon_uid": target_w.item_uid,
            "weapon_id": target_w.id,
            "consumed_item": consumed_item,
            "reusable_cell": reusable_cell,
            "shots_before": shots_before,
            "shots_after": max_shots,
            "max_shots": max_shots,
        }
        if reusable_cell:
            mechanics_line = (
                f"Recharged {target_w.name} ({shots_before}/{max_shots} -> {max_shots}/{max_shots}) "
                f"using reusable {display_name} (not consumed)."
            )
        else:
            mechanics_line = (
                f"Reloaded {target_w.name} ({shots_before}/{max_shots} -> {max_shots}/{max_shots}) "
                f"consuming 1x {display_name}."
            )
        flavor_line = f"{actor_name} swaps in {display_name}, bringing {target_w.name} back to full readiness!"
        log_line = f"{actor_name} uses {display_name} -> {mechanics_line}"

    else:
        raise ValueError(f"Unsupported usable_type '{usable_type}'.")

    recomputed_usable = get_usable_combat_inventory(updated_char, data)
    payload = {
        "usable_type": usable_type,
        "action_type": action_type,
        "item_name": display_name,
        "inventory_name": matched["inventory_name"],
        "catalog_id": catalog_id,
        "malfunctioned": False,
        "malfunction_roll": mal_roll,
        "condition_label": condition_label,
        "condition_chance": condition_chance,
        "action_result": action_result,
        "screen_absorbed": screen_absorbed,
        "target_new_energy_screen_hp": target_new_energy_screen_hp,
        "affected_monsters": affected_monsters,
        "target_stunned_turns": target_stunned_turns,
        "target_tear_gas_turns": target_tear_gas_turns,
        "cured_conditions": cured_conditions,
        "buff_applied": buff_applied,
        "force_field_hp_gained": force_field_hp_gained,
        "healed_hp": healed_hp,
        "new_character_hp": new_character_hp,
        "new_combat_hp": new_character_hp,
        "current_hp": new_character_hp,
        "flavor_line": flavor_line,
        "mechanics_line": mechanics_line,
        "log_line": log_line,
        "character": updated_char.model_dump(mode="json"),
        "usable_inventory": recomputed_usable,
    }
    if action_result.get("reloaded"):
        payload["reloaded"] = True
        payload["reusable_cell"] = bool(action_result.get("reusable_cell", False))
        payload["consumed_item"] = action_result.get("consumed_item")
        payload["shots_before"] = action_result.get("shots_before")
        payload["shots_after"] = action_result.get("shots_after")
        payload["max_shots"] = action_result.get("max_shots")
    return payload, updated_char


def resolve_player_rest_turn(
    data: GameData,
    *,
    character_name: str = "Explorer",
    melee_round: int = 1,
    fatigue_round: int = 1,
    weapon: EquippedWeapon | None = None,
    physical_strength: int = 10,
    mental_physical_double: bool = False,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Resolve a 1978 Catch Breath / Rest turn: lessen weapon fatigue by 1 and take a +1 AC guard."""
    generator = rng if rng is not None else random.Random()
    safe_round = max(1, int(melee_round or 1))
    prev_fatigue_round = max(1, int(fatigue_round or 1))
    new_fatigue_round = max(1, prev_fatigue_round - 1)
    ac_guard_bonus = 1

    fatigue_before = 0
    fatigue_after = 0
    weapon_name: str | None = None
    effective_wc_after: int | None = None

    if weapon is not None:
        weapon_name = weapon.name
        fatigue_before = compute_weapon_fatigue_penalty(
            data,
            weapon=weapon,
            melee_round=prev_fatigue_round,
            physical_strength=physical_strength,
            ignore_fatigue=mental_physical_double,
        )
        fatigue_after = compute_weapon_fatigue_penalty(
            data,
            weapon=weapon,
            melee_round=new_fatigue_round,
            physical_strength=physical_strength,
            ignore_fatigue=mental_physical_double,
        )
        effective_wc_after = max(0, int(weapon.weapon_class) - fatigue_after)

    flavor_line = narrate_player_rest_turn(
        character_name=character_name,
        weapon_name=weapon_name,
        fatigue_before=fatigue_before,
        fatigue_after=fatigue_after,
        rng=generator,
    )

    if weapon_name and fatigue_before > 0:
        mechanics_line = (
            f"Catch Breath (1978 p.21): {weapon_name} fatigue {fatigue_before} -> {fatigue_after} "
            f"(WC {effective_wc_after}) · Defensive guard (+{ac_guard_bonus} AC this round)"
        )
        summary = (
            f"{character_name} catches their breath: {weapon_name} fatigue reduced to -{fatigue_after} "
            f"(WC {effective_wc_after}) and +{ac_guard_bonus} AC defensive guard."
        )
    else:
        mechanics_line = (
            f"Hold & Guard: skipped attack · Defensive guard (+{ac_guard_bonus} AC this round)"
        )
        summary = f"{character_name} holds position in a defensive guard (+{ac_guard_bonus} AC this round)."

    return {
        "rested": True,
        "melee_round": safe_round,
        "previous_fatigue_round": prev_fatigue_round,
        "new_fatigue_round": new_fatigue_round,
        "fatigue_before": fatigue_before,
        "fatigue_after": fatigue_after,
        "weapon_name": weapon_name,
        "effective_weapon_class_after": effective_wc_after,
        "ac_guard_bonus": ac_guard_bonus,
        "flavor_line": flavor_line,
        "mechanics_line": mechanics_line,
        "log": summary,
        "log_line": summary,
        "summary": summary,
    }


def resolve_combat_aftermath(
    data: GameData,
    defeated_max_hps: list[int],
    roll_salvage_loot: bool = True,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Award 1978 Gamma World XP (sum of defeated monster max HP) and optional salvage."""
    generator = rng if rng is not None else random.Random()
    cleaned_hps = [max(0, int(hp)) for hp in defeated_max_hps]
    xp_awarded = sum(cleaned_hps)
    salvage = roll_salvage(rng=generator, data=data) if roll_salvage_loot else None

    if salvage:
        matched = salvage.get("matched_item")
        cond = salvage["condition"]["condition"]
        if matched:
            chart_label = matched.get("chart") or "A"
            salvage_summary = (
                f" Salvage (d100={salvage['roll']}): Unidentified Ancient Relic "
                f"(Chart {chart_label}, Condition: {cond}) — examine in Artifact Lab to identify."
            )
        else:
            salvage_summary = f" Salvage (d100={salvage['roll']}): {salvage['description']} ({cond})."
    else:
        salvage_summary = ""

    return {
        "defeated_count": len(cleaned_hps),
        "defeated_max_hps": cleaned_hps,
        "xp_awarded": xp_awarded,
        "salvage": salvage,
        "log_line": f"Combat victory! Earned {xp_awarded} XP from {len(cleaned_hps)} defeated foe(s).{salvage_summary}",
    }
