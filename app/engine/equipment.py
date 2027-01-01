"""Gamma World 1st Edition Equipment Outfitter, AC calculation, and field healing."""

from __future__ import annotations

import copy
import random
import re
import uuid
from typing import Any

from app.engine.characters import (
    CharacterSheet,
    CharacterType,
    EquippedArmor,
    EquippedWeapon,
    InventoryItem,
    MutationEntry,
    compute_initial_ac,
)
from app.engine.data_store import GameData
from app.engine.dice import roll_individual
from app.engine.inventory_state import (
    InventoryConflictError,
    format_stowed_notes,
    generate_item_uid,
    is_explorer_at_haven,
    parse_shots_from_notes,
    resolve_inventory_target,
    strip_shots_from_notes,
)

_RANGE_TO_DICE: dict[str, str] = {
    "1-3": "1d3",
    "1-4": "1d4",
    "1-6": "1d6",
    "1-8": "1d8",
    "1-10": "1d10",
    "1-12": "1d12",
    "2-5": "1d4+1",
    "2-7": "1d6+1",
    "2-8": "2d4",
    "3-18": "3d6",
}

_EFFECTIVE_RANGE_M_RE = re.compile(r"(?:effective\s+)?(\d+)\s*m\b", re.IGNORECASE)
_EFFECTIVE_RANGE_KM_RE = re.compile(r"(?:effective\s+)?(\d+)\s*km\b", re.IGNORECASE)
_DICE_OR_HP_RE = re.compile(
    r"\b(\d+d\d+(?:\s*[+-]\s*\d+)?|\d+\s*(?:hit\s*points?|hp))\b",
    re.IGNORECASE,
)
_SHOTS_RE = re.compile(r"\b(\d+)\s*(?:shots?|uses?)\b", re.IGNORECASE)
_CLIPS_COUNT_RE = re.compile(r"\b(\d+)\s*clips?\b", re.IGNORECASE)
_CLIPS_OF_RE = re.compile(r"\bclips?\s+of\s+(\d+)\b", re.IGNORECASE)
_PER_CLIP_RE = re.compile(
    r"\b(\d+)(?:\s*[-–]\s*\d+)?\s*(?:slugs?|darts?|rounds?)?\s*per\s+clip\b",
    re.IGNORECASE,
)

# (id, display_name, matrices_table_key, weapon_class, cost_key, is_ranged, max_shots, fatigue_key, notes)
_PRIMITIVE_WEAPON_SPECS: tuple[
    tuple[str, str, str, int, str, bool, int | None, str, str], ...
] = (
    ("club", "Club", "Club", 1, "standard", False, None, "Club", "Blunt wood or scrap metal club; can be thrown up to 10m."),
    ("dagger", "Dagger", "Dagger", 2, "standard", False, None, "Dagger", "Light blade; can be thrown up to 20m."),
    ("spear", "Spear", "Spear", 1, "standard", False, None, "Spear", "Versatile pole weapon; can be thrown up to 20m."),
    ("short-sword", "Short Sword", "Sword, Short", 3, "standard", False, None, "Sword, Long or Short", "Quick single-handed thrusting blade."),
    ("long-sword", "Long Sword", "Sword, Long", 3, "standard", False, None, "Sword, Long or Short", "Forged wasteland cutting and thrusting sword."),
    ("two-handed-sword", "Two-Handed Sword", "Sword, Two-handed", 3, "heavy", False, None, "Sword, Two-handed", "Heavy two-handed greatsword; devastating vs large foes."),
    ("battle-axe", "Battle Axe", "Axe, Battle", 2, "heavy", False, None, "Any Axe", "Heavy cleaving axe."),
    ("hand-axe", "Hand Axe", "Axe, Hand or Throwing", 2, "standard", False, None, "Any Axe", "Balanced hatchet; can be thrown up to 20m."),
    ("mace", "Mace", "Mace", 1, "standard", False, None, "Mace", "Flanged heavy impact weapon."),
    ("flail", "Flail", "Flail", 2, "heavy", False, None, "Flail", "Hinged striking head on chain and haft."),
    ("morning-star", "Morning Star", "Morning Star", 2, "heavy", False, None, "Morning Star", "Spiked heavy club."),
    ("pole-arms", "Pole Arms", "Pole Arms", 3, "heavy", False, None, "Pole Arms", "Long reach halberd, glaive, or pike."),
    ("javelin", "Javelin", "Javelin", 8, "standard", True, None, "Javelin", "Light throwing spear; 40m effective range."),
    ("bow", "Bow (with 15 Arrows)", "Arrow", 9, "bow", True, 15, "Any Bow", "Wasteland bow with quiver of 15 arrows; 100m effective range."),
    ("crossbow", "Crossbow (with 15 Bolts)", "Crossbow Bolt", 9, "crossbow", True, 15, "Any Bow", "Mechanical crossbow with case of 15 bolts; 120m effective range."),
    ("sling", "Sling", "Sling Stone", 9, "standard", True, None, "Sling", "Simple leather sling using stones; 80m effective range."),
)

CANONICAL_SUPPLY_NOTES: dict[str, str] = {
    "medi-kit": "Pre-Cataclysm trauma pack (restores 3d6 HP in combat or medical bay).",
    "field antidote": "Wasteland emergency antitoxin for 1978 2-round poison windows.",
    "anti-radiation serum": "Ancient isotope chelator negating radiation exposure.",
    "cur-in dose": "Pre-Cataclysm universal poison cure (100% cure, 0 damage).",
    "trail rations": "Preserved wasteland travel rations (1 day).",
    "alcohol fuel canister": "Refined wasteland alcohol fuel (+4 fuel for combustion & frontier Motor Pool rigs).",
}

_CONDITION_NOTE_RE = re.compile(
    r"\b(obviously\s+broken|poor|fair|good|excellent|perfect)\b(?:\s*\(\s*(\d{1,3})\s*%\s*(?:works)?\s*\))?",
    re.IGNORECASE,
)
_COND_PCT_DEFAULTS: dict[str, int] = {
    "obviously broken": 0,
    "poor": 20,
    "fair": 40,
    "good": 60,
    "excellent": 80,
    "perfect": 100,
}


def canonical_supply_notes(item_name: str, fallback: str = "") -> str:
    """Return canonical stack-friendly notes for core frontier survival supplies."""
    key = str(item_name or "").strip().lower()
    return CANONICAL_SUPPLY_NOTES.get(key, fallback)


def _stack_supply_item(
    inventory: list[InventoryItem],
    name: str,
    notes: str = "",
    quantity: int = 1,
    *,
    catalog_id: str = "",
    shots_remaining: int | None = None,
    max_shots: int | None = None,
    item_condition: str = "",
    item_uid: str = "",
    allow_stack: bool = True,
) -> list[InventoryItem]:
    copied = [entry.model_copy() for entry in inventory]
    norm_name = name.strip().lower()
    canonical_note = canonical_supply_notes(name, notes.strip())
    is_canonical_supply = norm_name in CANONICAL_SUPPLY_NOTES
    clean_catalog_id = (catalog_id or "").strip()
    clean_condition = (item_condition or "").strip()

    if allow_stack:
        for idx, entry in enumerate(copied):
            if (
                entry.relic_artifact_id
                or entry.name.strip().lower().startswith("unidentified ancient relic")
            ):
                continue
            if entry.name.strip().lower() != norm_name:
                continue
            if entry.shots_remaining != shots_remaining or entry.max_shots != max_shots:
                continue
            if (entry.item_condition or "") != clean_condition:
                continue
            if (entry.catalog_id or "") != clean_catalog_id:
                continue
            if (
                is_canonical_supply
                and shots_remaining is None
                and not clean_condition
            ) or entry.notes.strip() == canonical_note:
                copied[idx] = entry.model_copy(
                    update={
                        "quantity": entry.quantity + quantity,
                        "notes": canonical_note or entry.notes,
                    }
                )
                return copied

    existing_uids = {entry.item_uid for entry in copied if entry.item_uid}
    clean_uid = (item_uid or "").strip()
    if not clean_uid or clean_uid in existing_uids:
        clean_uid = generate_item_uid("inv")
        while clean_uid in existing_uids:
            clean_uid = generate_item_uid("inv")

    copied.append(
        InventoryItem(
            name=name[:160],
            quantity=quantity,
            notes=canonical_note[:500],
            catalog_id=clean_catalog_id[:120],
            shots_remaining=shots_remaining,
            max_shots=max_shots,
            item_condition=clean_condition[:80],
            item_uid=clean_uid[:64],
        )
    )
    return copied


def _stow_equipped_weapon(
    inventory: list[InventoryItem],
    weapon: EquippedWeapon,
) -> list[InventoryItem]:
    cond_tag = weapon.condition_label or _extract_condition_tag(weapon.notes) or ""
    notes = format_stowed_notes(
        condition_tag=cond_tag or None,
        shots_remaining=weapon.shots_remaining,
        max_shots=weapon.max_shots,
        fallback="Stowed equipped weapon",
    )
    allow_stack = (
        weapon.shots_remaining is None
        and weapon.max_shots is None
        and not cond_tag
    )
    return _stack_supply_item(
        inventory,
        weapon.name,
        notes=notes,
        quantity=1,
        catalog_id=weapon.id,
        shots_remaining=weapon.shots_remaining,
        max_shots=weapon.max_shots,
        item_condition=cond_tag,
        item_uid=weapon.item_uid,
        allow_stack=allow_stack,
    )


def _stow_equipped_armor(
    inventory: list[InventoryItem],
    armor: EquippedArmor,
) -> list[InventoryItem]:
    cond_tag = armor.condition_label or _extract_condition_tag(armor.notes) or ""
    notes = format_stowed_notes(
        condition_tag=cond_tag or None,
        fallback="Stowed equipped armor",
    )
    return _stack_supply_item(
        inventory,
        armor.name,
        notes=notes,
        quantity=1,
        catalog_id=armor.id,
        item_condition=cond_tag,
        item_uid=armor.item_uid,
        allow_stack=(not cond_tag),
    )


def _stow_equipped_shield(inventory: list[InventoryItem]) -> list[InventoryItem]:
    return _stack_supply_item(
        inventory,
        "Shield",
        notes="Stowed equipped shield",
        quantity=1,
        catalog_id="shield",
    )


def _extract_condition_tag(notes: str) -> str | None:
    if not notes:
        return None
    match = _CONDITION_NOTE_RE.search(notes)
    if not match:
        return None
    raw_label = " ".join(match.group(1).lower().split())
    title_label = "Obviously Broken" if raw_label == "obviously broken" else raw_label.title()
    pct = int(match.group(2)) if match.group(2) is not None else _COND_PCT_DEFAULTS.get(raw_label, 40)
    return f"Condition: {title_label} ({pct}% works)"


def _merge_condition_into_notes(existing_notes: str, cond_tag: str | None) -> str:
    cleaned = (existing_notes or "").strip()
    if not cond_tag:
        return cleaned[:500]
    if cond_tag.lower() in cleaned.lower():
        return cleaned[:500]
    return f"{cond_tag} · {cleaned}"[:500] if cleaned else cond_tag[:500]


_HEAL_MODES: dict[str, tuple[int, str, str]] = {
    "rest_day": (1, "Rest 1 Day", "1d6"),
    "medi_kit": (3, "Medi-Kit", "3d6"),
}


def _range_to_dice(expr: str | None) -> str:
    if not expr:
        return "1d6"
    cleaned = str(expr).strip()
    return _RANGE_TO_DICE.get(cleaned, cleaned)


def _lookup_common_costs(data: GameData) -> dict[str, int]:
    defaults = {
        "standard": 50,
        "heavy": 75,
        "bow": 75,
        "crossbow": 100,
        "shield": 50,
        "armor": 300,
    }
    if not isinstance(data.artifacts, dict):
        return defaults
    for row in data.artifacts.get("common_items", []):
        label = str(row.get("item", "")).strip().lower()
        cost = int(row.get("domars", 0))
        if cost <= 0:
            continue
        if "standard cut and thrust" in label:
            defaults["standard"] = cost
        elif "heavier and larger" in label:
            defaults["heavy"] = cost
        elif label == "bow":
            defaults["bow"] = cost
        elif label == "crossbow":
            defaults["crossbow"] = cost
        elif label == "shield":
            defaults["shield"] = cost
        elif label == "armor":
            defaults["armor"] = cost
    return defaults


def _parse_effective_range_m(range_text: str | None) -> int | None:
    if not range_text:
        return None
    km_match = _EFFECTIVE_RANGE_KM_RE.search(range_text)
    if km_match:
        return int(km_match.group(1)) * 1000
    m_match = _EFFECTIVE_RANGE_M_RE.search(range_text)
    if m_match:
        return int(m_match.group(1))
    return None


def _parse_artifact_damage_dice(damage_text: str | None) -> str:
    if not damage_text:
        return "Special"
    match = _DICE_OR_HP_RE.search(damage_text)
    if match:
        return match.group(1).strip()
    return damage_text.strip()


def _parse_max_shots(
    shots_text: str | None,
    description_text: str | None = None,
) -> int | None:
    if not shots_text:
        return None
    clips_match = _CLIPS_COUNT_RE.search(shots_text)
    if clips_match:
        num_clips = int(clips_match.group(1))
        desc = str(description_text or "")
        of_match = _CLIPS_OF_RE.search(desc)
        if of_match:
            return num_clips * int(of_match.group(1))
        per_match = _PER_CLIP_RE.search(desc)
        if per_match:
            return num_clips * int(per_match.group(1))
        return num_clips
    match = _SHOTS_RE.search(shots_text)
    if match:
        return int(match.group(1))
    return None


def _is_powered_source(power_source: str | None) -> bool:
    if not power_source:
        return False
    normalized = str(power_source).strip().lower()
    return normalized not in ("", "none", "n/a", "unpowered")


def get_outfitter_catalog(data: GameData) -> dict[str, Any]:
    """Build the 1978 Gamma World Outfitter catalog from matrices.json and artifacts.json."""
    matrices = data.matrices if isinstance(data.matrices, dict) else {}
    weapons_table = {
        str(row["weapon"]): row for row in matrices.get("weapons_damage_table", [])
    }
    armor_desc_by_ac = {
        int(row["class"]): str(row.get("description", ""))
        for row in matrices.get("armor_classes", [])
        if row.get("class") is not None
    }
    costs = _lookup_common_costs(data)

    primitive_weapons: list[dict[str, Any]] = []
    for (
        item_id,
        name,
        table_key,
        wc,
        cost_key,
        is_ranged,
        max_shots,
        fatigue_key,
        notes,
    ) in _PRIMITIVE_WEAPON_SPECS:
        row = weapons_table.get(table_key, {})
        damage_dice = _range_to_dice(row.get("damage_small_medium"))
        damage_large = _range_to_dice(row.get("damage_large")) if row.get("damage_large") else None
        range_m = row.get("effective_range_m")
        primitive_weapons.append(
            {
                "id": item_id,
                "name": name,
                "category": "primitive_weapon",
                "weapon_class": wc,
                "damage_dice": damage_dice,
                "damage_large": damage_large,
                "range_m": int(range_m) if range_m is not None else None,
                "domars_cost": costs[cost_key],
                "is_ranged": is_ranged,
                "is_powered": False,
                "max_shots": max_shots,
                "shots_remaining": max_shots,
                "fatigue_key": fatigue_key,
                "notes": notes,
                "image_url": f"/assets/images/items/{item_id}.webp",
            }
        )

    primitive_armors: list[dict[str, Any]] = [
        {
            "id": "furs-or-skins",
            "name": "Furs or Skins",
            "category": "primitive_armor",
            "base_ac": 8,
            "armor_class": 8,
            "domars_cost": 50,
            "is_powered": False,
            "notes": armor_desc_by_ac.get(8, "Furs or skins"),
            "image_url": "/assets/images/items/furs-or-skins.webp",
        },
        {
            "id": "cured-hide-armor",
            "name": "Cured Hide / Plant Fiber Armor",
            "category": "primitive_armor",
            "base_ac": 6,
            "armor_class": 6,
            "domars_cost": 150,
            "is_powered": False,
            "notes": armor_desc_by_ac.get(6, "Cured hide or plant fiber armor"),
            "image_url": "/assets/images/items/cured-hide-armor.webp",
        },
        {
            "id": "sheath-metal-armor",
            "name": "Sheath / Piece Metal Armor",
            "category": "primitive_armor",
            "base_ac": 4,
            "armor_class": 4,
            "domars_cost": costs["armor"],
            "is_powered": False,
            "notes": armor_desc_by_ac.get(4, "Sheath and piece metal armors"),
            "image_url": "/assets/images/items/sheath-metal-armor.webp",
        },
    ]

    shield: dict[str, Any] = {
        "id": "shield",
        "name": "Shield",
        "category": "shield",
        "ac_bonus": -1,
        "domars_cost": costs["shield"],
        "notes": "Improves Armor Class by -1 (minimum AC 1).",
        "image_url": "/assets/images/items/shield.webp",
    }

    artifact_weapons: list[dict[str, Any]] = []
    artifact_armors: list[dict[str, Any]] = []

    raw_items = (
        data.artifacts.get("items", []) if isinstance(data.artifacts, dict) else []
    )
    for item in raw_items:
        cat = str(item.get("category", ""))
        item_id = str(item["id"])
        power_source = item.get("power_source")
        is_powered = _is_powered_source(power_source)

        if item.get("weapon_class") is not None:
            raw_damage = item.get("damage")
            raw_range = item.get("range")
            shots_raw = item.get("shots_or_duration")
            max_shots = _parse_max_shots(shots_raw, item.get("description"))
            is_ranged = cat in ("pistols", "rifles", "grenades", "bombs_and_missiles")
            artifact_weapons.append(
                {
                    "id": item_id,
                    "name": str(item["name"]),
                    "category": cat,
                    "weapon_class": int(item["weapon_class"]),
                    "damage": raw_damage,
                    "damage_dice": _parse_artifact_damage_dice(raw_damage),
                    "damage_large": None,
                    "range": raw_range,
                    "range_m": _parse_effective_range_m(raw_range),
                    "domars_cost": 0,
                    "is_ranged": is_ranged,
                    "is_powered": is_powered,
                    "power_source": power_source,
                    "shots_or_duration": shots_raw,
                    "max_shots": max_shots,
                    "shots_remaining": max_shots,
                    "fatigue_key": None,
                    "notes": str(item.get("description") or raw_damage or ""),
                    "image_url": f"/assets/images/items/{item_id}.webp",
                }
            )

        if item.get("armor_class") is not None:
            ac_val = int(item["armor_class"])
            artifact_armors.append(
                {
                    "id": item_id,
                    "name": str(item["name"]),
                    "category": cat,
                    "base_ac": ac_val,
                    "armor_class": ac_val,
                    "domars_cost": 0,
                    "is_powered": is_powered,
                    "power_source": power_source,
                    "shots_or_duration": item.get("shots_or_duration"),
                    "damage": item.get("damage"),
                    "notes": str(item.get("description") or ""),
                    "image_url": f"/assets/images/items/{item_id}.webp",
                }
            )

    medical_items: list[dict[str, Any]] = [
        {
            "id": "medi_kit",
            "name": "Medi-Kit",
            "mode": "medi_kit",
            "heal_dice": "3d6",
            "domars_cost": 35,
            "notes": CANONICAL_SUPPLY_NOTES["medi-kit"],
        },
        {
            "id": "stim_dose",
            "name": "Stim Dose",
            "mode": "stim_dose",
            "heal_dice": None,
            "ps_bonus": 3,
            "dx_bonus": 1,
            "duration": "1 hour",
            "domars_cost": 75,
            "notes": (
                "Temporarily adds +3 Physical Strength and +1 Dexterity for 1 hour "
                "(does not heal HP). Must rest 4 hours afterward or permanently lose 1 PS."
            ),
        },
        {
            "id": "rest_day",
            "name": "Rest 1 Day",
            "mode": "rest_day",
            "heal_dice": "1d6",
            "domars_cost": 0,
            "notes": "Full day of camp rest (1978 1E rule). Restores 1d6 HP.",
        },
    ]

    return {
        "primitive_weapons": primitive_weapons,
        "primitive_armors": primitive_armors,
        "shield": shield,
        "artifact_weapons": artifact_weapons,
        "artifact_armors": artifact_armors,
        "medical_items": medical_items,
    }


def _compute_natural_mutation_ac(
    physical_mutations: list[MutationEntry] | list[dict[str, Any]],
    character_type: Any = None,
) -> int:
    """Return best (lowest) natural unarmored AC granted by physical mutations or Sentient Plant bark (1..10)."""
    natural_ac = compute_initial_ac(physical_mutations, character_type=character_type)
    for mutation in physical_mutations:
        name = (
            mutation.name
            if isinstance(mutation, MutationEntry)
            else str(mutation.get("name", ""))
        ).strip().lower()
        if "heightened dexterity" in name or "heightened agility" in name:
            natural_ac = min(natural_ac, 4)
        elif "total carapace" in name:
            natural_ac = min(natural_ac, 4)
        elif "partial carapace" in name or "thick hide" in name or "natural armor" in name or "carapace" in name or "texture change" in name:
            natural_ac = min(natural_ac, 6)
    return max(1, min(10, natural_ac))


def compute_armor_class(
    equipped_armor: EquippedArmor | None,
    equipped_shield: bool,
    physical_mutations: list[MutationEntry] | list[dict[str, Any]],
    character_type: Any = None,
) -> int:
    """Compute Gamma World 1E Armor Class with natural mutation/bark AC and shield."""
    base_ac = equipped_armor.base_ac if equipped_armor is not None else 10
    natural_ac = _compute_natural_mutation_ac(
        physical_mutations, character_type=character_type
    )

    effective_ac = min(base_ac, natural_ac)
    if equipped_shield:
        effective_ac -= 1
    return max(1, min(10, effective_ac))


def _find_catalog_weapon(catalog: dict[str, Any], item_id: str) -> dict[str, Any] | None:
    target = item_id.strip().lower()
    for group in ("primitive_weapons", "artifact_weapons"):
        for item in catalog[group]:
            if str(item["id"]).lower() == target:
                return item
    return None


def _find_catalog_armor(catalog: dict[str, Any], item_id: str) -> dict[str, Any] | None:
    target = item_id.strip().lower()
    for group in ("primitive_armors", "artifact_armors"):
        for item in catalog[group]:
            if str(item["id"]).lower() == target:
                return item
    return None


def equip_item_on_character(
    sheet: CharacterSheet,
    data: GameData,
    item_id: str | None,
    action: str,
    spend_domars: bool = False,
    *,
    item_uid: str | None = None,
    expected_revision: int | None = None,
    referee_override: bool = False,
    condition_tag: str | None = None,
    shots_remaining: int | None = None,
    max_shots: int | None = None,
) -> CharacterSheet:
    """Equip, unequip, or purchase weapons, armor, or shield on a CharacterSheet."""
    if expected_revision is not None and int(sheet.inventory_revision) != int(expected_revision):
        raise InventoryConflictError(
            "Inventory changed since this view loaded (stale inventory revision). "
            "Refresh and try again."
        )
    if spend_domars and not referee_override and not is_explorer_at_haven(sheet):
        raise ValueError(
            "Explorer is deployed away from Haven Outpost. Return to Haven (0, 0) to purchase gear."
        )

    catalog = get_outfitter_catalog(data)
    normalized_action = action.strip().lower()

    weapons = list(sheet.equipped_weapons)
    armor = sheet.equipped_armor
    shield_equipped = sheet.equipped_shield
    domars = sheet.domars
    inventory = [entry.model_copy() for entry in sheet.inventory]

    if normalized_action == "equip_weapon":
        if not item_id:
            raise ValueError("item_id is required for equip_weapon")
        found = _find_catalog_weapon(catalog, item_id)
        if found is None:
            raise ValueError(f"Unknown weapon item_id: {item_id!r}")
        cost = int(found.get("domars_cost", 0))
        if spend_domars and cost > 0:
            if domars < cost:
                raise ValueError(
                    f"Insufficient Domars: {found['name']} costs {cost} domars, "
                    f"character only has {domars}."
                )
            domars -= cost

        equipped_id = str(found["id"])
        existing_same = next((w for w in weapons if w.id == equipped_id), None)
        if existing_same is not None:
            inventory = _stow_equipped_weapon(inventory, existing_same)
            weapons = [w for w in weapons if w is not existing_same]

        resolved_max = max_shots if max_shots is not None else found.get("max_shots")
        resolved_shots = (
            shots_remaining
            if shots_remaining is not None
            else (max_shots if max_shots is not None else found.get("max_shots"))
        )
        if resolved_shots is not None and resolved_max is not None:
            resolved_shots = max(0, min(int(resolved_max), int(resolved_shots)))

        clean_cond = (condition_tag or "").strip()
        equipped = EquippedWeapon(
            id=equipped_id,
            name=str(found["name"]),
            weapon_class=int(found["weapon_class"]),
            damage_dice=str(found["damage_dice"]),
            damage_large=found.get("damage_large"),
            range_m=found.get("range_m"),
            is_ranged=bool(found.get("is_ranged", False)),
            is_powered=bool(found.get("is_powered", False)),
            shots_remaining=resolved_shots,
            max_shots=resolved_max,
            fatigue_key=found.get("fatigue_key"),
            notes=_merge_condition_into_notes(str(found.get("notes", "")), clean_cond or None),
            image_url=found.get("image_url"),
            item_uid=(item_uid or "").strip() or generate_item_uid("wpn"),
            condition_label=clean_cond[:80],
        )
        weapons.append(equipped)

    elif normalized_action == "unequip_weapon":
        clean_uid = (item_uid or "").strip()
        if clean_uid:
            removed_weapon = next((w for w in weapons if w.item_uid == clean_uid), None)
            if removed_weapon is None:
                raise InventoryConflictError(
                    f"Equipped weapon '{clean_uid}' is no longer equipped. Refresh and try again."
                )
        else:
            if not item_id:
                raise ValueError("item_id is required for unequip_weapon")
            target = item_id.strip().lower()
            removed_weapon = next((w for w in weapons if w.id.lower() == target), None)
            if removed_weapon is None:
                raise ValueError(f"Weapon {item_id!r} is not equipped on character")
        weapons = [w for w in weapons if w is not removed_weapon]
        inventory = _stow_equipped_weapon(inventory, removed_weapon)

    elif normalized_action == "equip_armor":
        if not item_id:
            raise ValueError("item_id is required for equip_armor")
        found = _find_catalog_armor(catalog, item_id)
        if found is None:
            raise ValueError(f"Unknown armor item_id: {item_id!r}")
        cost = int(found.get("domars_cost", 0))
        if spend_domars and cost > 0:
            if domars < cost:
                raise ValueError(
                    f"Insufficient Domars: {found['name']} costs {cost} domars, "
                    f"character only has {domars}."
                )
            domars -= cost

        if armor is not None:
            inventory = _stow_equipped_armor(inventory, armor)

        clean_cond = (condition_tag or "").strip()
        armor = EquippedArmor(
            id=str(found["id"]),
            name=str(found["name"]),
            base_ac=int(found["base_ac"]),
            is_powered=bool(found.get("is_powered", False)),
            notes=_merge_condition_into_notes(str(found.get("notes", "")), clean_cond or None),
            image_url=found.get("image_url"),
            item_uid=(item_uid or "").strip() or generate_item_uid("arm"),
            condition_label=clean_cond[:80],
        )

    elif normalized_action == "unequip_armor":
        if armor is not None:
            inventory = _stow_equipped_armor(inventory, armor)
        armor = None

    elif normalized_action == "equip_shield":
        if spend_domars:
            shield_cost = int(catalog["shield"]["domars_cost"])
            if domars < shield_cost:
                raise ValueError(
                    f"Insufficient Domars: Shield costs {shield_cost} domars, "
                    f"character only has {domars}."
                )
            domars -= shield_cost
        if shield_equipped:
            inventory = _stow_equipped_shield(inventory)
        shield_equipped = True

    elif normalized_action == "unequip_shield":
        if shield_equipped:
            inventory = _stow_equipped_shield(inventory)
            shield_equipped = False

    elif normalized_action == "toggle_shield":
        if shield_equipped:
            inventory = _stow_equipped_shield(inventory)
            shield_equipped = False
        else:
            if spend_domars:
                shield_cost = int(catalog["shield"]["domars_cost"])
                if domars < shield_cost:
                    raise ValueError(
                        f"Insufficient Domars: Shield costs {shield_cost} domars, "
                        f"character only has {domars}."
                    )
                domars -= shield_cost
            shield_equipped = True

    else:
        raise ValueError(
            f"Unsupported equip action {action!r}. Expected one of: "
            "equip_weapon, unequip_weapon, equip_armor, unequip_armor, "
            "equip_shield, unequip_shield, toggle_shield."
        )

    new_ac = compute_armor_class(
        armor, shield_equipped, sheet.physical_mutations, character_type=sheet.character_type
    )
    new_revision = (
        sheet.inventory_revision + 1
        if inventory != sheet.inventory
        else sheet.inventory_revision
    )
    return sheet.model_copy(
        update={
            "inventory": inventory,
            "inventory_revision": new_revision,
            "equipped_weapons": weapons,
            "equipped_armor": armor,
            "equipped_shield": shield_equipped,
            "domars": domars,
            "armor_class": new_ac,
        }
    )


def _is_medi_kit_item_name(name: str) -> bool:
    normalized = str(name or "").strip().lower()
    return (
        "medi-kit" in normalized
        or "medikit" in normalized
        or "medical kit" in normalized
    )


def _is_stim_dose_item_name(name: str) -> bool:
    normalized = str(name or "").strip().lower()
    return (
        "stim dose" in normalized
        or "stim-dose" in normalized
        or normalized == "stim"
    )


def _has_fatal_active_hazard(sheet: CharacterSheet) -> bool:
    for hazard in sheet.active_hazards:
        if isinstance(hazard, dict):
            if bool(hazard.get("fatal")):
                return True
            if str(hazard.get("note") or "").strip().lower() == "radiation_fatal":
                return True
            if bool(hazard.get("lethal_expired")):
                return True
        else:
            if bool(getattr(hazard, "fatal", False)):
                return True
            if str(getattr(hazard, "note", "") or "").strip().lower() == "radiation_fatal":
                return True
            if bool(getattr(hazard, "lethal_expired", False)):
                return True
    return False


def heal_character(
    sheet: CharacterSheet,
    mode: str,
    rng: random.Random | None = None,
    referee_override: bool = False,
    require_stim_inventory: bool = False,
) -> dict[str, Any]:
    """Heal a character using 1E rest (1d6) or Medi-Kit (3d6), or report 1E Stim Dose effects."""
    normalized = mode.strip().lower()
    if normalized == "stim_dose":
        stim_dose_consumed = False
        if not referee_override and require_stim_inventory:
            stim_idx = next(
                (
                    idx
                    for idx, item in enumerate(sheet.inventory)
                    if item.quantity >= 1 and _is_stim_dose_item_name(item.name)
                ),
                None,
            )
            if stim_idx is None:
                raise ValueError("Requires a Stim Dose in inventory.")
            stim_item = sheet.inventory[stim_idx]
            if stim_item.quantity > 1:
                sheet.inventory[stim_idx] = stim_item.model_copy(
                    update={"quantity": stim_item.quantity - 1}
                )
            else:
                sheet.inventory.pop(stim_idx)
            stim_dose_consumed = True
        note = (
            "Stim Dose (1978 1E rule): +3 Physical Strength and +1 Dexterity for 1 hour "
            "(does not restore HP). Patient must rest 4 hours afterward or permanently lose 1 PS."
        )
        return {
            "mode": "stim_dose",
            "label": "Stim Dose",
            "dice": "None",
            "rolls": [],
            "rolled_total": 0,
            "healed": 0,
            "previous_hp": sheet.current_hp,
            "current_hp": sheet.current_hp,
            "max_hp": sheet.max_hp,
            "ps_bonus": 3,
            "dx_bonus": 1,
            "duration": "1 hour",
            "rest_warning": "Must rest 4 hours afterward or permanently lose 1 point of Physical Strength.",
            "medi_kit_consumed": False,
            "stim_dose_consumed": stim_dose_consumed,
            "referee_override": bool(referee_override),
            "note": note,
        }

    if normalized not in _HEAL_MODES:
        valid = ", ".join(sorted([*_HEAL_MODES, "stim_dose"]))
        raise ValueError(f"Unknown healing mode {mode!r}. Expected one of: {valid}")

    if normalized == "rest_day":
        if sheet.current_hp <= 0 or _has_fatal_active_hazard(sheet):
            raise ValueError(
                "Fallen explorers at 0 HP or with fatal hazards cannot recover via ordinary rest — "
                "use a Medi-Kit, Rejuv-Chamber, or Life Ray."
            )

    medi_kit_consumed = False
    if normalized == "medi_kit" and not referee_override:
        medi_idx = next(
            (
                idx
                for idx, item in enumerate(sheet.inventory)
                if item.quantity >= 1 and _is_medi_kit_item_name(item.name)
            ),
            None,
        )
        if medi_idx is None:
            raise ValueError("Requires a Medi-Kit in inventory (or use Rest 1 Day).")
        medi_item = sheet.inventory[medi_idx]
        if medi_item.quantity > 1:
            sheet.inventory[medi_idx] = medi_item.model_copy(
                update={"quantity": medi_item.quantity - 1}
            )
        else:
            sheet.inventory.pop(medi_idx)
        medi_kit_consumed = True

    dice_count, label, dice_expr = _HEAL_MODES[normalized]
    generator = rng if rng is not None else random.Random()
    rolls = roll_individual(dice_count, 6, rng=generator)
    rolled_total = sum(rolls)

    previous_hp = sheet.current_hp
    new_hp = min(sheet.max_hp, previous_hp + rolled_total)
    healed = max(0, new_hp - previous_hp)

    if healed == 0 and previous_hp >= sheet.max_hp:
        note = f"{label} ({dice_expr} = {rolled_total}): already at full HP ({sheet.max_hp}/{sheet.max_hp})."
    else:
        note = (
            f"{label} rolled {dice_expr} {rolls} = {rolled_total}; "
            f"restored {healed} HP ({previous_hp} -> {new_hp}/{sheet.max_hp})."
        )

    return {
        "mode": normalized,
        "label": label,
        "dice": dice_expr,
        "rolls": rolls,
        "rolled_total": rolled_total,
        "healed": healed,
        "previous_hp": previous_hp,
        "current_hp": new_hp,
        "max_hp": sheet.max_hp,
        "medi_kit_consumed": medi_kit_consumed,
        "referee_override": bool(referee_override),
        "note": note,
    }


def _match_catalog_entry_by_name(
    catalog: dict[str, Any],
    item_name: str,
) -> tuple[str, dict[str, Any]] | None:
    """Resolve an inventory item name to ('weapon'|'armor'|'shield', catalog_dict)."""
    target = str(item_name or "").strip().lower()
    if not target:
        return None
    slug_target = re.sub(r"[^a-z0-9]+", "-", target).strip("-")

    shield_entry = catalog.get("shield")
    if isinstance(shield_entry, dict) and target in ("shield", "wooden shield", "metal shield"):
        return ("shield", shield_entry)

    for group in ("primitive_weapons", "artifact_weapons"):
        for item in catalog.get(group, []):
            item_id = str(item.get("id", "")).lower()
            name_low = str(item.get("name", "")).lower()
            base_name = re.sub(r"\s*\([^)]*\)", "", name_low).strip()
            if target in (item_id, name_low, base_name) or slug_target == item_id:
                return ("weapon", item)

    for group in ("primitive_armors", "artifact_armors"):
        for item in catalog.get(group, []):
            item_id = str(item.get("id", "")).lower()
            name_low = str(item.get("name", "")).lower()
            base_name = re.sub(r"\s*\([^)]*\)", "", name_low).strip()
            if target in (item_id, name_low, base_name) or slug_target == item_id:
                return ("armor", item)

    # Common 1978 Trading Post armor label fallback
    if target == "armor":
        sheath = _find_catalog_armor(catalog, "sheath-metal-armor")
        if sheath is not None:
            return ("armor", sheath)
    return None


def equip_inventory_item_on_character(
    sheet: CharacterSheet,
    data: GameData,
    inventory_index: int | None = None,
    *,
    item_uid: str | None = None,
    expected_revision: int | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Equip an owned weapon, armor, or shield directly from inventory onto a character sheet."""
    target_idx = resolve_inventory_target(
        sheet,
        inventory_index=inventory_index,
        item_uid=item_uid,
        expected_revision=expected_revision,
    )
    slot = sheet.inventory[target_idx]
    if slot.quantity <= 0:
        raise ValueError(f"Inventory slot '{slot.name}' is empty.")

    catalog = get_outfitter_catalog(data)
    matched: tuple[str, dict[str, Any]] | None = None
    clean_catalog_id = (slot.catalog_id or "").strip().lower()
    if clean_catalog_id:
        if clean_catalog_id == "shield" and isinstance(catalog.get("shield"), dict):
            matched = ("shield", catalog["shield"])
        else:
            found_weapon = _find_catalog_weapon(catalog, clean_catalog_id)
            if found_weapon is not None:
                matched = ("weapon", found_weapon)
            else:
                found_armor = _find_catalog_armor(catalog, clean_catalog_id)
                if found_armor is not None:
                    matched = ("armor", found_armor)
    if matched is None:
        matched = _match_catalog_entry_by_name(catalog, slot.name)
    if matched is None:
        raise ValueError(f"'{slot.name}' cannot be equipped as a weapon, armor, or shield.")

    kind, found = matched
    cond_tag = slot.item_condition or _extract_condition_tag(slot.notes)
    parsed_shots, parsed_max = parse_shots_from_notes(slot.notes)
    inventory = [entry.model_copy() for entry in sheet.inventory]

    # Remove 1 unit from inventory
    if slot.quantity > 1:
        inventory[target_idx] = slot.model_copy(update={"quantity": slot.quantity - 1})
    else:
        inventory.pop(target_idx)

    weapons = list(sheet.equipped_weapons)
    armor = sheet.equipped_armor
    shield_equipped = sheet.equipped_shield
    stowed_previous: str | None = None

    if kind == "weapon":
        resolved_max = (
            slot.max_shots
            if slot.max_shots is not None
            else (parsed_max if parsed_max is not None else found.get("max_shots"))
        )
        resolved_shots = (
            slot.shots_remaining
            if slot.shots_remaining is not None
            else (parsed_shots if parsed_shots is not None else resolved_max)
        )
        if resolved_shots is not None and resolved_max is not None:
            resolved_shots = max(0, min(int(resolved_max), int(resolved_shots)))
        equipped_uid = (
            slot.item_uid
            if (slot.quantity == 1 and slot.item_uid)
            else generate_item_uid("wpn")
        )
        base_notes = strip_shots_from_notes(str(found.get("notes", "")))
        equipped_weapon = EquippedWeapon(
            id=str(found["id"]),
            name=str(found["name"]),
            weapon_class=int(found["weapon_class"]),
            damage_dice=str(found["damage_dice"]),
            damage_large=found.get("damage_large"),
            range_m=found.get("range_m"),
            is_ranged=bool(found.get("is_ranged", False)),
            is_powered=bool(found.get("is_powered", False)),
            shots_remaining=resolved_shots,
            max_shots=resolved_max,
            fatigue_key=found.get("fatigue_key"),
            notes=_merge_condition_into_notes(base_notes, cond_tag),
            image_url=found.get("image_url"),
            item_uid=equipped_uid,
            condition_label=(cond_tag or "")[:80],
        )
        existing_same = next((w for w in weapons if w.id == equipped_weapon.id), None)
        if existing_same is not None:
            stowed_previous = existing_same.name
            inventory = _stow_equipped_weapon(inventory, existing_same)
            weapons = [w for w in weapons if w is not existing_same]
        weapons.append(equipped_weapon)
        message = f"Equipped {equipped_weapon.name} from pack."
    elif kind == "armor":
        if armor is not None:
            stowed_previous = armor.name
            inventory = _stow_equipped_armor(inventory, armor)
        armor_uid = (
            slot.item_uid
            if (slot.quantity == 1 and slot.item_uid)
            else generate_item_uid("arm")
        )
        armor = EquippedArmor(
            id=str(found["id"]),
            name=str(found["name"]),
            base_ac=int(found["base_ac"]),
            is_powered=bool(found.get("is_powered", False)),
            notes=_merge_condition_into_notes(str(found.get("notes", "")), cond_tag),
            image_url=found.get("image_url"),
            item_uid=armor_uid,
            condition_label=(cond_tag or "")[:80],
        )
        message = f"Equipped {armor.name} (base AC {armor.base_ac}) from pack."
    else:
        if shield_equipped:
            stowed_previous = "Shield"
            inventory = _stow_equipped_shield(inventory)
        shield_equipped = True
        message = "Equipped Shield (-1 AC) from pack."

    new_ac = compute_armor_class(
        armor, shield_equipped, sheet.physical_mutations, character_type=sheet.character_type
    )
    updated = sheet.model_copy(
        deep=True,
        update={
            "inventory": inventory,
            "inventory_revision": sheet.inventory_revision + 1,
            "equipped_weapons": weapons,
            "equipped_armor": armor,
            "equipped_shield": shield_equipped,
            "armor_class": new_ac,
        },
    )
    return (
        {
            "equipped_kind": kind,
            "item_name": str(found["name"]),
            "stowed_previous": stowed_previous,
            "new_ac": new_ac,
            "message": message,
        },
        updated,
    )


def apply_haven_starter_kit(
    sheet: CharacterSheet,
    data: GameData,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Grant the once-per-explorer Haven Frontier Starter Kit (weapon, dagger, armor, meds, >=60 domars)."""
    haven_state = copy.deepcopy(sheet.haven_state) if isinstance(sheet.haven_state, dict) else {}
    if bool(haven_state.get("starter_kit_claimed")):
        raise ValueError("Haven Frontier Starter Kit has already been claimed for this explorer.")

    working = sheet.model_copy(deep=True)
    ps_score = int(working.attributes.physical_strength)
    cn_score = int(working.attributes.constitution)

    primary_weapon_id = (
        "spear"
        if (ps_score >= 12 or working.character_type in (CharacterType.PSH, CharacterType.HUMANOID))
        else "club"
    )
    armor_id = "cured-hide-armor" if (ps_score >= 13 or cn_score >= 13) else "furs-or-skins"

    granted_items: list[str] = []
    equipped_ids = {w.id.lower() for w in working.equipped_weapons}
    for weapon_id in (primary_weapon_id, "dagger"):
        if weapon_id not in equipped_ids:
            working = equip_item_on_character(
                working,
                data,
                item_id=weapon_id,
                action="equip_weapon",
                spend_domars=False,
            )
            equipped_ids.add(weapon_id)
            granted_items.append(weapon_id.replace("-", " ").title())

    if working.equipped_armor is None:
        working = equip_item_on_character(
            working,
            data,
            item_id=armor_id,
            action="equip_armor",
            spend_domars=False,
        )
        granted_items.append(
            working.equipped_armor.name if working.equipped_armor is not None else armor_id
        )

    updated_inv = _stack_supply_item(
        working.inventory,
        "Medi-Kit",
        notes=CANONICAL_SUPPLY_NOTES["medi-kit"],
        quantity=1,
    )
    updated_inv = _stack_supply_item(
        updated_inv,
        "Field Antidote",
        notes=CANONICAL_SUPPLY_NOTES["field antidote"],
        quantity=1,
    )
    granted_items.extend(["1x Medi-Kit", "1x Field Antidote"])

    domars_before = int(working.domars)
    domars_after = max(60, domars_before)
    domars_added = domars_after - domars_before
    if domars_added > 0:
        granted_items.append(f"+{domars_added} Domars (topped up to {domars_after})")

    haven_state["starter_kit_claimed"] = True
    explorer_name = working.name or "Explorer"
    flavor = (
        f"Caravan Master Tilda and Doc Vex press a weathered frontier pack into {explorer_name}'s hands "
        "by the Haven stockade gate: 'No scout leaves our palisade bare-handed in 2471.'"
    )
    mechanics = f"Claimed Haven Frontier Starter Kit: {', '.join(granted_items)} (AC {working.armor_class})."
    journal_entry = {
        "id": f"jrnl-{uuid.uuid4().hex[:8]}",
        "day": 1,
        "watch": 1,
        "watch_label": "Dawn",
        "hex_coord": "(0, 0)",
        "terrain": "clear",
        "event_type": "settlement",
        "title": "Haven Outpost · Frontier Starter Kit",
        "flavor": flavor,
        "mechanics": mechanics,
    }
    updated_journal = [journal_entry, *copy.deepcopy(working.campaign_journal)][:120]

    updated = working.model_copy(
        deep=True,
        update={
            "inventory": updated_inv,
            "domars": domars_after,
            "haven_state": haven_state,
            "campaign_journal": updated_journal,
        },
    )
    return (
        {
            "claimed": True,
            "granted_items": granted_items,
            "domars_added": domars_added,
            "new_domars": domars_after,
            "new_ac": updated.armor_class,
            "flavor_line": flavor,
            "message": mechanics,
        },
        updated,
    )
