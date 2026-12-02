"""Gamma World 1st Edition Combat Arena engine."""

from __future__ import annotations

import random
import re
from typing import Any

from app.engine.artifacts import roll_salvage
from app.engine.characters import (
    CharacterSheet,
    EquippedWeapon,
    has_total_carapace,
)
from app.engine.combat_flavor import (
    classify_weapon_kind,
    narrate_combat_start,
    narrate_inventory_use,
    narrate_monster_attack,
    narrate_monster_morale,
    narrate_paralysis_recovery,
    narrate_player_mental_attack,
    narrate_player_weapon_attack,
)
from app.engine.creatures import get_creature, roll_creature_encounter
from app.engine.data_store import GameData
from app.engine.dice import parse_and_roll, roll_dice, roll_individual
from app.engine.equipment import (
    equip_item_on_character,
    get_outfitter_catalog,
    heal_character,
)
from app.engine.matrices import (
    resolve_mental_attack,
    resolve_physical_attack_m1,
    resolve_physical_attack_m2,
    resolve_poison,
    resolve_radiation,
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
    r"(?:poison\s+(?:attack|claws|spines|scales|bite|sting|spit|gas|darts?)\b[^.]{0,45}?\bintensity\s+(\d+))"
    r"|(?:\bintensity\s+(\d+)\s+(?:paralytic\s+)?(?:contact\s+)?poison\b)",
    re.IGNORECASE,
)
_POISON_RANDOM_RE = re.compile(
    r"poison\s+(?:attack|claws|spines|scales|bite|sting|spit|gas)[^.]{0,40}random\s+intensity",
    re.IGNORECASE,
)
_POISON_PARALYTIC_RE = re.compile(
    r"\bparalytic(?:\s+contact)?\s+poison\b|\bpoison[^.]{0,35}\bparaly",
    re.IGNORECASE,
)
_RADIATION_INTENSITY_RE = re.compile(
    r"(?:radiation\s+(?:attack|beam|blast|emission|pulse|ray)\b[^.]{0,45}?\bintensity\s+(\d+))"
    r"|(?:\bintensity\s+(\d+)\s+radiation\b)",
    re.IGNORECASE,
)
_RADIATION_RANDOM_RE = re.compile(
    r"radiation[^.]{0,40}random\s+intensity|emits?\s+[^.]{0,30}radiation",
    re.IGNORECASE,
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
    if "tentacle" in lowered:
        return "tentacle"
    if "spit" in lowered:
        return "spit"
    if "sting" in lowered or "proboscis" in lowered or "spine" in lowered:
        return "sting"
    if "acid" in lowered:
        return "acid"
    if "spore" in lowered:
        return "spore"
    if "claw" in lowered or "talon" in lowered:
        return "claw"
    if "bite" in lowered or "fang" in lowered or "jaw" in lowered:
        return "bite"
    if "radiation" in lowered and "emits" in lowered:
        return "radiation"
    return "generic"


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


def parse_creature_combat_profile(creature: dict[str, Any]) -> dict[str, Any]:
    """Extract combat AC, HD, structured attacks, Mental Strength, immunities, and hazards."""
    stats = creature.get("stats", {})
    raw_cp = creature.get("combat_profile")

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
            attacks = [
                _normalize_structured_attack(
                    {
                        "name": "Attack",
                        "count": 1,
                        "damage_dice": "1d6",
                        "attack_type": "melee",
                        "flavor_kind": "generic",
                    }
                )
            ]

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

    ability_chunks: list[str] = []
    for ability in creature.get("special_abilities", []):
        ability_chunks.append(
            f"{ability.get('name', '')}: {ability.get('description', '')}"
        )
    full_text = " ".join([str(creature.get("description", "")), *ability_chunks])

    # Extract attack damage dice (prefer explicit damage mentions, skip intensity rolls)
    damage_dice: str | None = None
    paren_match = _DICE_PAREN_DAMAGE_RE.search(full_text)
    if paren_match:
        damage_dice = paren_match.group(1).replace(" ", "")
    else:
        explicit_match = _DAMAGE_DICE_EXPLICIT_RE.search(full_text)
        if explicit_match:
            damage_dice = explicit_match.group(1).replace(" ", "")
        else:
            for match in _GENERIC_DICE_RE.finditer(full_text):
                start = max(0, match.start() - 25)
                context = full_text[start : match.start()].lower()
                if "intensity" in context:
                    continue
                damage_dice = match.group(1).replace(" ", "")
                break
    if not damage_dice:
        damage_dice = "1d6"

    # Extract Mental Strength (default 10)
    ms_match = _MS_RE.search(full_text)
    raw_ms = (
        ms_match.group(1) or ms_match.group(2) or ms_match.group(3)
        if ms_match
        else None
    )
    mental_strength = _clamp(int(raw_ms), 3, 18) if raw_ms else 10

    # Extract Poison attack intensity (ignore poison resistance/immunity)
    poison_intensity: int | None = None
    poison_random = False
    p_match = _POISON_INTENSITY_RE.search(full_text)
    if p_match:
        raw_p = p_match.group(1) or p_match.group(2)
        if raw_p:
            poison_intensity = _clamp(int(raw_p), 3, 18)
    elif _POISON_RANDOM_RE.search(full_text):
        poison_random = True
    poison_paralytic = bool(
        (poison_intensity is not None or poison_random)
        and _POISON_PARALYTIC_RE.search(full_text)
    )

    # Extract Radiation attack intensity (ignore radiation resistance/detection)
    radiation_intensity: int | None = None
    radiation_random = False
    r_match = _RADIATION_INTENSITY_RE.search(full_text)
    if r_match:
        raw_r = r_match.group(1) or r_match.group(2)
        if raw_r:
            radiation_intensity = _clamp(int(raw_r), 3, 18)
    elif _RADIATION_RANDOM_RE.search(full_text):
        lowered = full_text.lower()
        if "radiation" in lowered and not (
            "radiation resistance" in lowered
            and "random intensity" not in lowered
            and "emits" not in lowered
        ):
            radiation_random = True

    synthesized_attacks = [
        _normalize_structured_attack(
            {
                "name": "Attack",
                "count": 1,
                "damage_dice": damage_dice,
                "attack_type": "melee",
                "flavor_kind": _infer_fallback_flavor_kind(full_text),
                "poison_intensity": poison_intensity,
                "poison_random": poison_random,
                "poison_paralytic": poison_paralytic,
                "radiation_intensity": radiation_intensity,
                "radiation_random": radiation_random,
                "mental_attack_ms": None,
                "special_note": None,
            }
        )
    ]
    hazards = _summarize_hazards_from_attacks(synthesized_attacks)

    return {
        "armor_class": armor_class,
        "hit_dice": hit_dice,
        "damage_dice": damage_dice,
        "mental_strength": mental_strength,
        "attack_mode": "all",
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
        "attacks_summary": (
            f"HD {hit_dice} (Matrix II), {damage_dice} damage"
            + (f" + {', '.join(hazards)}" if hazards else "")
        ),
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

        # 1. Medical items (Medi-Kit & Stim Dose)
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
                    "inventory_name": raw_name,
                    "quantity": inv_item.quantity,
                    "notes": inv_item.notes,
                    "usable_type": "medi_kit",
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
                    "inventory_name": raw_name,
                    "quantity": inv_item.quantity,
                    "notes": inv_item.notes,
                    "usable_type": "stim_dose",
                    "catalog_id": "stim_dose",
                    "display_name": "Stim Dose",
                    "image_url": "/assets/images/items/stim-dose.webp",
                    "summary": "+3 PS, +1 DX for 1 hour",
                    "weapon": None,
                }
            )
            continue

        # 2. Explicit alias match
        matched_kind: str | None = None
        matched_id: str | None = None

        alias_target = _EXPLICIT_ITEM_ALIASES.get(norm) or _EXPLICIT_ITEM_ALIASES.get(norm_sing)
        if alias_target:
            if alias_target in weapons_by_id:
                matched_kind, matched_id = "weapon", alias_target
            elif alias_target in armors_by_id:
                matched_kind, matched_id = "armor", alias_target

        # 3. Exact normalized catalog match
        if matched_id is None:
            for key, kind, cid in candidates:
                if norm == key or norm_sing == key:
                    matched_kind, matched_id = kind, cid
                    break

        # 4. Whole-phrase containment match (for e.g. "Ancient Fragmentation Grenade", "Rusty Long Sword")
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
            is_throwable = _is_throwable_catalog_weapon(cat_weapon)
            usable_type = "throwable" if is_throwable else "equip_weapon"
            weapon_dict = _catalog_weapon_to_dict(cat_weapon, single_use=is_throwable)
            if is_throwable:
                summary = f"WC {cat_weapon['weapon_class']} · {cat_weapon['damage_dice']} (Single-use)"
            else:
                shots_txt = f" · {cat_weapon['max_shots']} shots" if cat_weapon.get("max_shots") else ""
                summary = f"WC {cat_weapon['weapon_class']} · {cat_weapon['damage_dice']}{shots_txt}"
            usable.append(
                {
                    "inventory_index": idx,
                    "inventory_name": raw_name,
                    "quantity": inv_item.quantity,
                    "notes": inv_item.notes,
                    "usable_type": usable_type,
                    "catalog_id": matched_id,
                    "display_name": str(cat_weapon["name"]),
                    "image_url": cat_weapon.get("image_url"),
                    "summary": summary,
                    "weapon": weapon_dict,
                }
            )
        elif matched_kind == "armor" and matched_id is not None:
            cat_armor = armors_by_id[matched_id]
            powered_txt = " (Powered)" if cat_armor.get("is_powered") else ""
            usable.append(
                {
                    "inventory_index": idx,
                    "inventory_name": raw_name,
                    "quantity": inv_item.quantity,
                    "notes": inv_item.notes,
                    "usable_type": "equip_armor",
                    "catalog_id": matched_id,
                    "display_name": str(cat_armor["name"]),
                    "image_url": cat_armor.get("image_url"),
                    "summary": f"Base AC {cat_armor['base_ac']}{powered_txt}",
                    "weapon": None,
                }
            )

    return usable


def start_combat(
    data: GameData,
    creature_slug: str,
    character: CharacterSheet | None = None,
    wild: bool = False,
    encounter_individuals: list[dict[str, Any]] | None = None,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Initialize a Gamma World 1E Combat Arena encounter."""
    creature = get_creature(data, creature_slug)
    if creature is None:
        raise ValueError(f"Creature '{creature_slug}' not found")

    generator = rng if rng is not None else random.Random()
    profile = parse_creature_combat_profile(creature)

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
    monsters: list[dict[str, Any]] = [
        {
            "index": ind["index"],
            "label": f"{creature['name']} #{ind['index']}" if count > 1 else creature["name"],
            "max_hp": ind["hp"],
            "current_hp": ind["hp"],
            "alive": True,
            "ac": profile["armor_class"],
        }
        for ind in encounter["individuals"]
    ]

    player_dx = character.attributes.dexterity if character is not None else 10
    monster_dx = 10
    player_tiebreaker = roll_dice(1, 6, rng=generator)
    monster_tiebreaker = roll_dice(1, 6, rng=generator)

    if player_dx > monster_dx:
        first_actor = "player"
        init_note = f"Player DX {player_dx} > Monster DX {monster_dx}: Player acts first."
    elif monster_dx > player_dx:
        first_actor = "monster"
        init_note = f"Monster DX {monster_dx} > Player DX {player_dx}: Monsters act first."
    elif player_tiebreaker >= monster_tiebreaker:
        first_actor = "player"
        init_note = (
            f"DX tied at {player_dx} (1d6 tiebreaker: Player {player_tiebreaker} vs "
            f"Monster {monster_tiebreaker}): Player acts first."
        )
    else:
        first_actor = "monster"
        init_note = (
            f"DX tied at {player_dx} (1d6 tiebreaker: Player {player_tiebreaker} vs "
            f"Monster {monster_tiebreaker}): Monsters act first."
        )

    usable_inventory = (
        get_usable_combat_inventory(character, data) if character is not None else []
    )

    character_snapshot: dict[str, Any] | None = None
    if character is not None:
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
            "equipped_weapons": [w.model_dump(mode="json") for w in character.equipped_weapons],
            "equipped_armor": (
                character.equipped_armor.model_dump(mode="json")
                if character.equipped_armor is not None
                else None
            ),
            "equipped_shield": character.equipped_shield,
            "has_total_carapace": has_total_carapace(character.physical_mutations),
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

    return {
        "creature": creature,
        "profile": profile,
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
            "monster_dx": monster_dx,
            "player_tiebreaker": player_tiebreaker,
            "monster_tiebreaker": monster_tiebreaker,
            "first_actor": first_actor,
            "note": init_note,
        },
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
) -> int:
    """Compute positive fatigue penalty magnitude for a weapon on a given melee round."""
    if weapon.is_powered or not weapon.fatigue_key or melee_round < 1:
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
    return max(0, raw_penalty - ps_relief)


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
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Resolve a player weapon attack using Physical Attack Matrix I, fatigue, ammo, and immunities."""
    generator = rng if rng is not None else random.Random()
    safe_ac = _clamp(target_ac, 1, 10)
    safe_round = max(1, melee_round)
    effective_ps = max(1, min(30, character.attributes.physical_strength + ps_bonus))
    effective_dx = max(1, min(30, character.attributes.dexterity + dx_bonus))
    attacker_name = character.name or "Character"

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
            "previous_target_hp": target_hp,
            "new_target_hp": target_hp,
            "target_defeated": target_hp <= 0,
            "shots_remaining": 0,
            "special_effect": None,
            "instant_kill": False,
            "flavor_line": flavor_line,
            "mechanics_line": mechanics_line,
            "log_line": log_line,
        }

    fatigue_penalty = compute_weapon_fatigue_penalty(
        data,
        weapon=weapon,
        melee_round=safe_round,
        physical_strength=effective_ps,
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
            "previous_target_hp": target_hp,
            "new_target_hp": target_hp,
            "target_defeated": target_hp <= 0,
            "shots_remaining": shots_remaining,
            "special_effect": None,
            "instant_kill": False,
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

    hit = bool(m1["hit"])
    damage = 0
    damage_rolls: list[int] = []
    ps_damage_mod = 0 if weapon.is_ranged else _ps_damage_modifier(effective_ps)
    special_effect: str | None = None
    instant_kill = False

    if hit:
        try:
            rolled = parse_and_roll(weapon.damage_dice, rng=generator)
            damage_rolls = list(rolled.rolls)
            damage = max(1, rolled.total + ps_damage_mod)
        except ValueError:
            damage = 0
            special_effect = weapon.damage_dice
            lowered_effect = special_effect.lower()
            if "instant death" in lowered_effect or "disintegration" in lowered_effect:
                instant_kill = True

    if instant_kill:
        new_target_hp = 0
        target_defeated = True
    else:
        new_target_hp = max(0, target_hp - damage)
        target_defeated = new_target_hp <= 0

    if not can_attack:
        mechanics_line = f"Round {safe_round}, Fatigue -{fatigue_penalty}: unable to strike with {weapon.name}."
        log_line = (
            f"{attacker_name} is too fatigued to strike with {weapon.name} "
            f"(Round {safe_round}, Fatigue -{fatigue_penalty})."
        )
    elif hit:
        roll_summary = (
            f"WC {m1['effective_weapon_class']} vs AC {safe_ac}: "
            f"rolled {m1['raw_roll']}{m1['dx_modifier']:+d}={m1['modified_roll']} vs {m1['needed_roll']}+"
        )
        if instant_kill and special_effect:
            mechanics_line = f"{roll_summary} -> {special_effect} (HP {target_hp} -> 0)"
            log_line = (
                f"{attacker_name} HITS with {weapon.name} ({roll_summary}) "
                f"-> {special_effect}! Target defeated (HP {target_hp} -> 0; unshielded living targets only)."
            )
        elif special_effect:
            mechanics_line = f"{roll_summary} -> Special: {special_effect}"
            log_line = (
                f"{attacker_name} HITS with {weapon.name} ({roll_summary}) "
                f"-> Special effect: {special_effect}."
            )
        else:
            ps_part = f" {ps_damage_mod:+d} PS" if ps_damage_mod else ""
            mechanics_line = (
                f"{roll_summary} -> {damage} dmg ({weapon.damage_dice}{ps_part}; "
                f"HP {target_hp} -> {new_target_hp})"
            )
            log_line = (
                f"{attacker_name} HITS with {weapon.name} ({roll_summary}) "
                f"for {damage} damage ({weapon.damage_dice}{ps_part}; HP {target_hp} -> {new_target_hp})."
            )
    else:
        mechanics_line = (
            f"WC {m1['effective_weapon_class']} vs AC {safe_ac}: "
            f"rolled {m1['raw_roll']}{m1['dx_modifier']:+d}={m1['modified_roll']}, "
            f"needed {m1['needed_roll']}+ (MISS)"
        )
        log_line = (
            f"{attacker_name} MISSES with {weapon.name} (WC {m1['effective_weapon_class']} vs AC {safe_ac}: "
            f"rolled {m1['raw_roll']}{m1['dx_modifier']:+d}={m1['modified_roll']}, needed {m1['needed_roll']}+)."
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
        instant_kill=instant_kill,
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
        "immune": False,
        "immune_tag": None,
        "hit": hit,
        "needed_roll": m1["needed_roll"],
        "raw_roll": m1["raw_roll"],
        "dx_modifier": m1["dx_modifier"],
        "modified_roll": m1["modified_roll"],
        "damage_dice": weapon.damage_dice,
        "damage_rolls": damage_rolls,
        "ps_damage_mod": ps_damage_mod,
        "damage": damage,
        "previous_target_hp": target_hp,
        "new_target_hp": new_target_hp,
        "target_defeated": target_defeated,
        "shots_remaining": shots_remaining,
        "special_effect": special_effect,
        "instant_kill": instant_kill,
        "flavor_line": flavor_line,
        "mechanics_line": mechanics_line,
        "log_line": log_line,
    }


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
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Resolve a player psionic power on the 1978 Mental Attack Matrix with 1E power rules."""
    generator = rng if rng is not None else random.Random()
    attacker_ms = _clamp(character.attributes.mental_strength, 3, 18)
    defender_ms = _clamp(target_ms, 3, 18)
    safe_round = max(1, melee_round)
    lowered = mutation_name.strip().lower()
    attacker_name = character.name or "Character"

    # Mental Blast: usable every other melee turn per 1978 1E rules (pp. 12-13)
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
        return {
            "mutation_name": mutation_name,
            "is_damaging": True,
            "can_attack": False,
            "on_cooldown": True,
            "cooldown_turns": 1,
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
            "previous_target_hp": target_hp,
            "new_target_hp": target_hp,
            "target_defeated": target_hp <= 0,
            "effect_note": note,
            "flavor_line": flavor_line,
            "mechanics_line": note,
            "log_line": f"{attacker_name} cannot use {mutation_name} on Round {safe_round}: {note}",
        }

    # Defensive / non-targeting powers (Force Field Generation) and defects
    if "force field" in lowered:
        barrier_rolls = roll_individual(5, 6, rng=generator)
        barrier_hp = sum(barrier_rolls)
        note = (
            f"Force Field Generation creates a personal energy wall absorbing {barrier_hp} HP "
            f"(5d6: {barrier_rolls}) of physical damage for up to 1 hour (1/day; does not damage targets)."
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
        return {
            "mutation_name": mutation_name,
            "is_damaging": False,
            "can_attack": True,
            "on_cooldown": False,
            "cooldown_turns": 0,
            "immune": False,
            "immune_tag": None,
            "force_field_hp": barrier_hp,
            "attacker_ms": attacker_ms,
            "defender_ms": defender_ms,
            "needed_roll": None,
            "raw_roll": None,
            "auto_hit": True,
            "no_effect": False,
            "hit": True,
            "damage_rolls": [],
            "damage": 0,
            "previous_target_hp": target_hp,
            "new_target_hp": target_hp,
            "target_defeated": target_hp <= 0,
            "effect_note": note,
            "flavor_line": flavor_line,
            "mechanics_line": f"Force Field Barrier: {barrier_hp} HP (5d6: {barrier_rolls})",
            "log_line": f"{attacker_name} activates {mutation_name} -> {note}",
        }

    if any(k in lowered for k in _DEFECT_MENTAL_KEYWORDS):
        note = f"{mutation_name} is a mental defect and cannot be used as an attack."
        flavor_line = narrate_player_mental_attack(
            attacker=attacker_name,
            mutation_name=mutation_name,
            target=target_name,
            is_defect=True,
            rng=generator,
        )
        return {
            "mutation_name": mutation_name,
            "is_damaging": False,
            "can_attack": False,
            "on_cooldown": False,
            "cooldown_turns": 0,
            "immune": False,
            "immune_tag": None,
            "attacker_ms": attacker_ms,
            "defender_ms": defender_ms,
            "needed_roll": None,
            "raw_roll": None,
            "auto_hit": False,
            "no_effect": True,
            "hit": False,
            "damage_rolls": [],
            "damage": 0,
            "previous_target_hp": target_hp,
            "new_target_hp": target_hp,
            "target_defeated": target_hp <= 0,
            "effect_note": note,
            "flavor_line": flavor_line,
            "mechanics_line": note,
            "log_line": f"{attacker_name} cannot attack with {mutation_name}: {note}",
        }

    immune_tag = _match_mental_immunity(mutation_name, target_immunities)
    if immune_tag is not None:
        note = f"Target is immune to {immune_tag} attacks; {mutation_name} has no effect."
        flavor_line = narrate_player_mental_attack(
            attacker=attacker_name,
            mutation_name=mutation_name,
            target=target_name,
            immune_tag=immune_tag,
            rng=generator,
        )
        return {
            "mutation_name": mutation_name,
            "is_damaging": False,
            "can_attack": True,
            "on_cooldown": False,
            "cooldown_turns": 0,
            "immune": True,
            "immune_tag": immune_tag,
            "attacker_ms": attacker_ms,
            "defender_ms": defender_ms,
            "needed_roll": None,
            "raw_roll": None,
            "auto_hit": False,
            "no_effect": True,
            "hit": False,
            "damage_rolls": [],
            "damage": 0,
            "previous_target_hp": target_hp,
            "new_target_hp": target_hp,
            "target_defeated": target_hp <= 0,
            "effect_note": note,
            "flavor_line": flavor_line,
            "mechanics_line": f"Target immune to {immune_tag} -> NO EFFECT.",
            "log_line": f"{attacker_name} uses {mutation_name} -> NO EFFECT ({note})",
        }

    result = resolve_mental_attack(
        data,
        attacker_ms=attacker_ms,
        defender_ms=defender_ms,
        rng=generator,
    )

    is_damaging = False
    damage_rolls: list[int] = []
    damage = 0
    cooldown_turns = 0
    extra: dict[str, Any] = {}
    effect_note = ""

    if result["hit"]:
        if "mental blast" in lowered:
            is_damaging = True
            cooldown_turns = 1
            damage_rolls = roll_individual(3, 6, rng=generator)
            damage = sum(damage_rolls)
            effect_note = (
                f"Inflicts {damage} psychic damage (3d6: {damage_rolls}; range 15m, usable every other melee turn)."
            )
        elif "death field" in lowered:
            is_damaging = True
            damage = max(0, target_hp - 1)
            incap_turns = roll_dice(1, 20, rng=generator)
            extra["caster_incapacitated_turns"] = incap_turns
            effect_note = (
                f"Death Field drains all beings within 20m down to 1 HP (-{damage} HP on target). "
                f"Caster is incapacitated for {incap_turns} melee turns (1d20)."
            )
        elif "life leech" in lowered:
            is_damaging = True
            damage = 6
            extra["leeched_hp"] = 6
            effect_note = (
                "Life Leech drains 6 HP from each intelligent/semi-intelligent being in range "
                "and adds 6 temporary leeched HP to the mutant (lasts 24 hours)."
            )
        elif "cryokinesis" in lowered or "pyrokinesis" in lowered:
            is_damaging = True
            damage_rolls = roll_individual(1, 6, rng=generator)
            damage = sum(damage_rolls)
            effect_note = (
                f"Inflicts {damage} damage on turn 1 (1d6: {damage_rolls}; builds up to 10d6 "
                f"with undisturbed concentration over 10 melee turns)."
            )
        elif "molecular disruption" in lowered:
            is_damaging = False
            living_pct = min(100, attacker_ms * 5)
            d100_roll = roll_dice(1, 100, rng=generator)
            disrupted = d100_roll <= living_pct
            extra["disruption_roll"] = d100_roll
            extra["disruption_target_pct"] = living_pct
            extra["disruption_succeeded"] = disrupted
            effect_note = (
                f"Molecular Disruption (5%/MS = {living_pct}%, rolled {d100_roll}): "
                f"{'SUCCEEDS (destroys up to 50 kg of living matter; referee resolves)' if disrupted else 'FAILS'}. "
                f"Caster is reduced to 1 HP and half movement for 1 full day."
            )
        else:
            is_damaging = False
            effect_note = f"{mutation_name} takes effect on target (non-damaging utility mutation)."
    elif result["no_effect"]:
        effect_note = "Target Mental Strength is too high; no effect (NE)."
    else:
        effect_note = "Target resists the mental assault."

    new_target_hp = max(0, target_hp - damage)
    target_defeated = new_target_hp <= 0

    if result["auto_hit"]:
        roll_desc = "Auto-Hit (A)"
    elif result["no_effect"]:
        roll_desc = "No Effect (NE)"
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

    return {
        "mutation_name": mutation_name,
        "is_damaging": is_damaging,
        "can_attack": True,
        "on_cooldown": False,
        "cooldown_turns": cooldown_turns,
        "immune": False,
        "immune_tag": None,
        "attacker_ms": attacker_ms,
        "defender_ms": defender_ms,
        "needed_roll": result["needed_roll"],
        "raw_roll": result["raw_roll"],
        "auto_hit": result["auto_hit"],
        "no_effect": result["no_effect"],
        "hit": result["hit"],
        "damage_rolls": damage_rolls,
        "damage": damage,
        "previous_target_hp": target_hp,
        "new_target_hp": new_target_hp,
        "target_defeated": target_defeated,
        "effect_note": effect_note,
        "flavor_line": flavor_line,
        "mechanics_line": mechanics_line,
        "log_line": log_line,
        **extra,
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
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Resolve living monsters' structured attacks (Matrix II & Mental), Force Field, hazards, and Morale."""
    generator = rng if rng is not None else random.Random()
    profile = parse_creature_combat_profile(creature)
    safe_ac = _clamp(character_ac, 1, 10)
    safe_cn = _clamp(character_cn, 3, 18)
    safe_ms = _clamp(character_ms, 3, 18)
    remaining_ff = max(0, int(force_field_hp))
    total_ff_absorbed = 0

    active_monsters = [m for m in living_monsters if m.get("alive", True)]
    log_lines: list[str] = []
    log_entries: list[dict[str, str]] = []

    morale: dict[str, Any] = {
        "checked": False,
        "rolls": [],
        "total": None,
        "threshold": 7,
        "outcome": "not_checked",
        "retreated": False,
        "note": "Morale check not triggered (more than half of group remains).",
    }

    morale_retreated: bool | None = None
    if active_monsters and total_initial_count > 0 and len(active_monsters) <= total_initial_count / 2:
        morale_rolls = roll_individual(2, 6, rng=generator)
        morale_total = sum(morale_rolls)
        retreated = morale_total > 7
        morale_retreated = retreated
        morale = {
            "checked": True,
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
            return {
                "creature_slug": creature["slug"],
                "creature_name": creature["name"],
                "morale": morale,
                "attacks": [],
                "total_damage": 0,
                "force_field_absorbed": 0,
                "remaining_force_field_hp": remaining_ff,
                "previous_character_hp": character_hp,
                "new_character_hp": character_hp,
                "character_defeated": character_hp <= 0,
                "hazard_death": False,
                "character_paralyzed": False,
                "carapace_active": has_total_carapace_defense,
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

    for idx, monster in enumerate(active_monsters, start=1):
        label = str(monster.get("label") or f"{creature['name']} #{monster.get('index', idx)}")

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

            hit = False
            damage = 0
            raw_damage = 0
            carapace_halved = False
            ff_absorbed = 0
            ff_broken = False
            ff_left_after = remaining_ff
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
                            damage = raw_damage
                            damage_rolls = list(rolled.rolls)
                            total_damage += damage
                        except ValueError:
                            raw_damage = 0
                            damage = 0
                    if damage > 0:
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
                hit = bool(m2["hit"])
                hd_bracket = m2["hd_bracket"]
                needed_roll = m2["needed_roll"]
                raw_roll = m2["raw_roll"]

                if hit:
                    if atk_dmg_dice not in ("0", "", "none", "special"):
                        try:
                            rolled = parse_and_roll(atk_dmg_dice, rng=generator)
                            raw_damage = max(1, rolled.total)
                            damage_rolls = list(rolled.rolls)
                        except ValueError:
                            raw_damage = 0

                    after_carapace = raw_damage
                    if has_total_carapace_defense and raw_damage > 0:
                        after_carapace = max(1, raw_damage // 2)
                        carapace_halved = True

                    if remaining_ff > 0 and after_carapace > 0:
                        ff_absorbed = min(remaining_ff, after_carapace)
                        remaining_ff -= ff_absorbed
                        total_ff_absorbed += ff_absorbed
                        damage = after_carapace - ff_absorbed
                        ff_broken = remaining_ff == 0
                        ff_left_after = remaining_ff
                    else:
                        damage = after_carapace
                        ff_left_after = remaining_ff

                    total_damage += damage

                    mods_notes: list[str] = []
                    if carapace_halved:
                        mods_notes.append(f"halved from {raw_damage} by Total Carapace")
                    if ff_absorbed > 0:
                        mods_notes.append(
                            f"{ff_absorbed} absorbed by Force Field ({ff_left_after} HP left)"
                        )
                    mods_suffix = f", {', '.join(mods_notes)}" if mods_notes else ""

                    atk_label = f" [{atk_name}]" if atk_name.lower() != "attack" else ""
                    if raw_damage > 0:
                        mechanics_line = (
                            f"{atk_name} (HD {profile['hit_dice']} [{hd_bracket}] vs AC {safe_ac}: "
                            f"rolled {raw_roll} vs {needed_roll}+) -> {damage} dmg ({atk_dmg_dice}{mods_suffix})"
                        )
                        line = (
                            f"{label}{atk_label} HITS (HD {profile['hit_dice']} [{hd_bracket}] vs AC {safe_ac}: "
                            f"rolled {raw_roll} vs {needed_roll}+) "
                            f"for {damage} damage ({atk_dmg_dice}{mods_suffix})."
                        )
                    else:
                        note_part = f" ({special_note})" if special_note else ""
                        mechanics_line = (
                            f"{atk_name} (HD {profile['hit_dice']} [{hd_bracket}] vs AC {safe_ac}: "
                            f"rolled {raw_roll} vs {needed_roll}+) -> HIT{note_part}"
                        )
                        line = (
                            f"{label}{atk_label} HITS (HD {profile['hit_dice']} [{hd_bracket}] vs AC {safe_ac}: "
                            f"rolled {raw_roll} vs {needed_roll}+){note_part}."
                        )
                else:
                    atk_label = f" [{atk_name}]" if atk_name.lower() != "attack" else ""
                    mechanics_line = (
                        f"{atk_name} (HD {profile['hit_dice']} [{hd_bracket}] vs AC {safe_ac}: "
                        f"rolled {raw_roll}, needed {needed_roll}+) -> MISS"
                    )
                    line = (
                        f"{label}{atk_label} MISSES (HD {profile['hit_dice']} [{hd_bracket}] vs AC {safe_ac}: "
                        f"rolled {raw_roll}, needed {needed_roll}+)."
                    )

            # Hazard checks on hit (skip physical contact poison if Force Field completely stopped a physical blow)
            poison_blocked_by_ff = raw_damage > 0 and ff_absorbed > 0 and damage == 0
            if hit:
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
                    if spec.get("poison_paralytic"):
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
                        total_damage += int(radiation_result["damage_total"])
                    if radiation_result.get("is_death"):
                        hazard_death = True
                    rad_txt = f"Radiation (Int {r_int} vs CN {safe_cn}): {radiation_result['label']}."
                    line = f"{line} {rad_txt}"
                    mechanics_line = f"{mechanics_line} | {rad_txt}"

            log_lines.append(line)
            attacks.append(
                {
                    "monster_index": monster.get("index", idx),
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
                    "force_field_absorbed": ff_absorbed,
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
                    "force_field_absorbed": ff_absorbed,
                    "remaining_force_field_hp": ff_left_after,
                    "force_field_broken": ff_broken,
                    "mechanics_line": mechanics_line,
                    "log_line": line,
                }
            )

    # Generate all narration strictly AFTER mechanical dice rolls so seeded
    # mechanical comparisons (e.g. normal vs Total Carapace) stay 100% in lockstep.
    flavor_rng = random.Random(generator.getrandbits(32))
    if morale_retreated is False:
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

    target_label = (character_name or "the explorer").strip() or "the explorer"
    for atk_entry, meta in zip(attacks, narration_meta, strict=True):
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
        atk_entry["flavor_line"] = flavor_line
        if not meta["hit"]:
            tone = "miss"
        elif meta["force_field_absorbed"] > 0 and meta["damage"] == 0:
            tone = "info"
        else:
            tone = "danger"
        log_entries.append(
            {
                "tone": tone,
                "flavor": flavor_line,
                "mechanics": meta["mechanics_line"],
                "text": meta["log_line"],
            }
        )

    new_character_hp = character_hp - total_damage
    character_defeated = new_character_hp <= 0 or hazard_death
    paralysis_turns = roll_dice(1, 6, rng=generator) if character_paralyzed else 0

    return {
        "creature_slug": creature["slug"],
        "creature_name": creature["name"],
        "morale": morale,
        "attacks": attacks,
        "total_damage": total_damage,
        "force_field_absorbed": total_ff_absorbed,
        "remaining_force_field_hp": remaining_ff,
        "previous_character_hp": character_hp,
        "new_character_hp": new_character_hp,
        "character_defeated": character_defeated,
        "hazard_death": hazard_death,
        "character_paralyzed": character_paralyzed,
        "paralysis_turns": paralysis_turns,
        "carapace_active": has_total_carapace_defense,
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


def _decrement_inventory_index(character: CharacterSheet, inventory_index: int) -> CharacterSheet:
    new_inv = []
    for idx, item in enumerate(character.inventory):
        if idx == inventory_index:
            remaining = item.quantity - 1
            if remaining > 0:
                new_inv.append(item.model_copy(update={"quantity": remaining}))
        else:
            new_inv.append(item)
    return character.model_copy(update={"inventory": new_inv})


def resolve_inventory_item_use(
    data: GameData,
    character: CharacterSheet,
    inventory_index: int,
    *,
    target_ac: int = 10,
    target_hp: int = 10,
    melee_round: int = 1,
    ps_bonus: int = 0,
    dx_bonus: int = 0,
    target_immunities: list[str] | None = None,
    target_name: str = "the target",
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Use a combat-usable item from a character's inventory (throwable, Medi-Kit, Stim Dose, equip)."""
    if inventory_index < 0 or inventory_index >= len(character.inventory):
        raise ValueError(f"Invalid inventory_index {inventory_index}.")

    usable_list = get_usable_combat_inventory(character, data)
    matched = next((u for u in usable_list if u["inventory_index"] == inventory_index), None)
    if matched is None:
        raw_name = character.inventory[inventory_index].name
        raise ValueError(f"Inventory item '{raw_name}' at index {inventory_index} is not usable in combat.")

    generator = rng if rng is not None else random.Random()
    actor_name = character.name or "Character"
    usable_type = str(matched["usable_type"])
    display_name = str(matched["display_name"])

    updated_char = _decrement_inventory_index(character, inventory_index)
    action_result: dict[str, Any]

    if usable_type == "throwable":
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
            rng=generator,
        )
        flavor_line = action_result["flavor_line"]
        mechanics_line = action_result["mechanics_line"]
        log_line = action_result["log_line"]

    elif usable_type == "medi_kit":
        action_result = heal_character(character, mode="medi_kit", rng=generator)
        updated_char = updated_char.model_copy(update={"current_hp": action_result["current_hp"]})
        flavor_rng = random.Random(generator.getrandbits(32))
        flavor_line = narrate_inventory_use(
            actor=actor_name,
            item_name=display_name,
            usable_type="medi_kit",
            healed=int(action_result["healed"]),
            rng=flavor_rng,
        )
        mechanics_line = str(action_result["note"])
        log_line = f"{actor_name} uses {display_name} from pack -> {mechanics_line}"

    elif usable_type == "stim_dose":
        action_result = heal_character(character, mode="stim_dose", rng=generator)
        flavor_rng = random.Random(generator.getrandbits(32))
        flavor_line = narrate_inventory_use(
            actor=actor_name,
            item_name=display_name,
            usable_type="stim_dose",
            rng=flavor_rng,
        )
        mechanics_line = str(action_result["note"])
        log_line = f"{actor_name} injects {display_name} from pack -> {mechanics_line}"

    elif usable_type == "equip_weapon":
        updated_char = equip_item_on_character(
            updated_char,
            data,
            item_id=str(matched["catalog_id"]),
            action="equip_weapon",
            spend_domars=False,
        )
        equipped_w = next(
            (w for w in updated_char.equipped_weapons if w.id == matched["catalog_id"]),
            None,
        )
        action_result = {
            "action": "equip_weapon",
            "catalog_id": matched["catalog_id"],
            "equipped_weapon": equipped_w.model_dump(mode="json") if equipped_w else None,
        }
        flavor_line = narrate_inventory_use(
            actor=actor_name,
            item_name=display_name,
            usable_type="equip_weapon",
            rng=generator,
        )
        mechanics_line = f"Equipped {display_name} ({matched['summary']})."
        log_line = f"{actor_name} quick-equips {display_name} from pack ({matched['summary']})."

    elif usable_type == "equip_armor":
        updated_char = equip_item_on_character(
            updated_char,
            data,
            item_id=str(matched["catalog_id"]),
            action="equip_armor",
            spend_domars=False,
        )
        action_result = {
            "action": "equip_armor",
            "catalog_id": matched["catalog_id"],
            "equipped_armor": (
                updated_char.equipped_armor.model_dump(mode="json")
                if updated_char.equipped_armor is not None
                else None
            ),
            "armor_class": updated_char.armor_class,
        }
        flavor_line = narrate_inventory_use(
            actor=actor_name,
            item_name=display_name,
            usable_type="equip_armor",
            rng=generator,
        )
        mechanics_line = f"Equipped {display_name} -> Effective AC {updated_char.armor_class}."
        log_line = f"{actor_name} quick-equips {display_name} from pack (AC {updated_char.armor_class})."

    else:
        raise ValueError(f"Unsupported usable_type '{usable_type}'.")

    recomputed_usable = get_usable_combat_inventory(updated_char, data)
    payload = {
        "usable_type": usable_type,
        "item_name": display_name,
        "inventory_name": matched["inventory_name"],
        "catalog_id": matched["catalog_id"],
        "action_result": action_result,
        "flavor_line": flavor_line,
        "mechanics_line": mechanics_line,
        "log_line": log_line,
        "character": updated_char.model_dump(mode="json"),
        "usable_inventory": recomputed_usable,
    }
    return payload, updated_char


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
