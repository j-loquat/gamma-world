"""Core inventory identity, revision tracking, Haven checks, and note helpers."""

from __future__ import annotations

import hashlib
import re
import uuid
from typing import Any

from app.engine.characters import CharacterSheet, EquippedArmor, EquippedWeapon, InventoryItem

MAX_CURRENCY_VALUE: int = 10_000_000
_MAX_UID_LEN = 64
_MAX_NOTES_LEN = 500

_SHOTS_PREFIX_RE = re.compile(r"\bshots?\s*[:=]?\s*(\d+)\s*/\s*(\d+)\b", re.IGNORECASE)
_SHOTS_SUFFIX_RE = re.compile(r"\b(\d+)\s*/\s*(\d+)\s*shots?\b", re.IGNORECASE)
_PAREN_SHOTS_RE = re.compile(
    r"\(\s*(?:shots?\s*[:=]?\s*\d+\s*/\s*\d+|\d+\s*/\s*\d+\s*shots?)\s*\)",
    re.IGNORECASE,
)


class InventoryConflictError(ValueError):
    """Raised when an inventory action targets a stale revision or mismatched pack slot."""


def is_explorer_at_haven(character: CharacterSheet) -> bool:
    """Return True when the explorer is at Haven (no expedition or on a settlement hex)."""
    exp = character.expedition_state
    if not isinstance(exp, dict):
        return True

    raw_q = exp.get("current_q", 0)
    raw_r = exp.get("current_r", 0)
    try:
        current_q = 0 if raw_q is None else int(raw_q)
        current_r = 0 if raw_r is None else int(raw_r)
    except (TypeError, ValueError):
        return False

    hexes = exp.get("hexes")
    if isinstance(hexes, list):
        for hex_tile in hexes:
            if not isinstance(hex_tile, dict):
                continue
            try:
                tile_q = int(hex_tile.get("q"))  # type: ignore[arg-type]
                tile_r = int(hex_tile.get("r"))  # type: ignore[arg-type]
            except (TypeError, ValueError):
                continue
            if tile_q == current_q and tile_r == current_r:
                return str(hex_tile.get("poi") or "").strip().lower() == "settlement"

    return current_q == 0 and current_r == 0


def generate_item_uid(prefix: str = "inv") -> str:
    """Generate a fresh unique item identifier with the given short prefix."""
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


def deterministic_legacy_item_uid(
    char_id: str,
    index: int,
    name: str,
    notes: str,
    prefix: str = "inv",
) -> str:
    """Derive a stable UID for legacy items lacking persisted identifiers."""
    payload = f"{char_id}|{index}|{name.strip()}|{notes.strip()}".encode("utf-8")
    digest = hashlib.sha256(payload).hexdigest()[:10]
    return f"{prefix}-{digest}"


def _unique_deterministic_uid(base: str, seen: set[str]) -> str:
    candidate = base[:_MAX_UID_LEN]
    if candidate not in seen:
        return candidate
    suffix = 2
    while True:
        suffix_str = f"-{suffix}"
        trimmed = base[: _MAX_UID_LEN - len(suffix_str)]
        candidate = f"{trimmed}{suffix_str}"
        if candidate not in seen:
            return candidate
        suffix += 1


def _unique_random_uid(prefix: str, seen: set[str]) -> str:
    while True:
        candidate = generate_item_uid(prefix)[:_MAX_UID_LEN]
        if candidate not in seen:
            return candidate


def ensure_inventory_uids(
    inventory: list[InventoryItem],
    *,
    char_id: str | None = None,
    deterministic: bool = False,
) -> tuple[list[InventoryItem], bool]:
    """Ensure every pack item has a non-empty, unique item_uid within the list."""
    safe_char_id = char_id or ""
    seen: set[str] = set()
    normalized: list[InventoryItem] = []
    changed = False

    for idx, entry in enumerate(inventory):
        raw_uid = entry.item_uid.strip()
        if raw_uid and raw_uid not in seen:
            uid = raw_uid
        elif deterministic:
            base = (
                raw_uid
                if raw_uid
                else deterministic_legacy_item_uid(
                    safe_char_id, idx, entry.name, entry.notes, prefix="inv"
                )
            )
            uid = _unique_deterministic_uid(base, seen)
        else:
            uid = _unique_random_uid("inv", seen)

        seen.add(uid)
        if uid != entry.item_uid:
            normalized.append(entry.model_copy(update={"item_uid": uid}))
            changed = True
        else:
            normalized.append(entry)

    return normalized, changed


def ensure_equipment_uids(
    sheet: CharacterSheet,
    *,
    char_id: str | None = None,
    deterministic: bool = False,
) -> CharacterSheet:
    """Ensure inventory, equipped weapons, and equipped armor all carry unique item_uids."""
    effective_char_id = char_id if char_id is not None else (sheet.id or "")
    updates: dict[str, Any] = {}

    normalized_inv, inv_changed = ensure_inventory_uids(
        sheet.inventory,
        char_id=effective_char_id,
        deterministic=deterministic,
    )
    if inv_changed:
        updates["inventory"] = normalized_inv

    seen_weapons: set[str] = set()
    normalized_weapons: list[EquippedWeapon] = []
    weapons_changed = False
    for idx, weapon in enumerate(sheet.equipped_weapons):
        raw_uid = weapon.item_uid.strip()
        if raw_uid and raw_uid not in seen_weapons:
            uid = raw_uid
        elif deterministic:
            base = (
                raw_uid
                if raw_uid
                else deterministic_legacy_item_uid(
                    effective_char_id,
                    idx,
                    weapon.name,
                    weapon.notes or weapon.id,
                    prefix="wpn",
                )
            )
            uid = _unique_deterministic_uid(base, seen_weapons)
        else:
            uid = _unique_random_uid("wpn", seen_weapons)

        seen_weapons.add(uid)
        if uid != weapon.item_uid:
            normalized_weapons.append(weapon.model_copy(update={"item_uid": uid}))
            weapons_changed = True
        else:
            normalized_weapons.append(weapon)

    if weapons_changed:
        updates["equipped_weapons"] = normalized_weapons

    if sheet.equipped_armor is not None:
        armor: EquippedArmor = sheet.equipped_armor
        raw_armor_uid = armor.item_uid.strip()
        if raw_armor_uid:
            armor_uid = raw_armor_uid
        elif deterministic:
            armor_uid = deterministic_legacy_item_uid(
                effective_char_id,
                0,
                armor.name,
                armor.notes or armor.id,
                prefix="arm",
            )
        else:
            armor_uid = generate_item_uid("arm")[:_MAX_UID_LEN]

        if armor_uid != armor.item_uid:
            updates["equipped_armor"] = armor.model_copy(update={"item_uid": armor_uid})

    if not updates:
        return sheet
    return sheet.model_copy(update=updates)


def inventory_structure_signature(inventory: list[InventoryItem]) -> list[tuple[Any, ...]]:
    """Return a structural signature excluding internal relic locking/examination metadata."""
    return [
        (
            entry.item_uid,
            entry.name,
            entry.quantity,
            entry.notes,
            entry.catalog_id,
            entry.shots_remaining,
            entry.max_shots,
            entry.item_condition,
        )
        for entry in inventory
    ]


def resolve_inventory_target(
    character: CharacterSheet,
    *,
    inventory_index: int | None = None,
    item_uid: str | None = None,
    expected_revision: int | None = None,
    expected_item_name: str | None = None,
) -> int:
    """Resolve and validate a target pack slot by revision, item_uid, or index."""
    if expected_revision is not None and int(character.inventory_revision) != int(expected_revision):
        raise InventoryConflictError(
            "Inventory changed since this view loaded (stale inventory revision). "
            "Refresh and try again."
        )

    cleaned_uid = (item_uid or "").strip()
    cleaned_expected_name = (expected_item_name or "").strip().lower()

    if cleaned_uid:
        for idx, entry in enumerate(character.inventory):
            if entry.item_uid == cleaned_uid:
                if (
                    cleaned_expected_name
                    and entry.name.strip().lower() != cleaned_expected_name
                ):
                    raise InventoryConflictError(
                        "Inventory slot contents changed since this view loaded. "
                        "Refresh and try again."
                    )
                return idx
        raise InventoryConflictError(
            "That pack item is no longer in this explorer's inventory "
            "(it may have already been sold, equipped, or moved). Refresh and try again."
        )

    if inventory_index is None:
        raise ValueError("Either item_uid or inventory_index is required.")
    if inventory_index < 0 or inventory_index >= len(character.inventory):
        raise ValueError(f"Invalid inventory_index: {inventory_index!r}")

    if (
        cleaned_expected_name
        and character.inventory[inventory_index].name.strip().lower() != cleaned_expected_name
    ):
        raise InventoryConflictError(
            "Inventory slot contents changed since this view loaded. Refresh and try again."
        )
    return inventory_index


def parse_shots_from_notes(notes: str) -> tuple[int | None, int | None]:
    """Parse remaining and maximum shots from note text such as 'Shots: 12/75'."""
    if not notes:
        return (None, None)
    match = _SHOTS_PREFIX_RE.search(notes)
    if match:
        return (int(match.group(1)), int(match.group(2)))
    match = _SHOTS_SUFFIX_RE.search(notes)
    if match:
        return (int(match.group(1)), int(match.group(2)))
    return (None, None)


def strip_shots_from_notes(notes: str) -> str:
    """Remove embedded Shots X/Y segments from note text without leaving stray delimiters."""
    if not notes:
        return ""
    if parse_shots_from_notes(notes) == (None, None):
        return notes.strip()

    kept: list[str] = []
    for segment in re.split(r"\s*[·|]\s*", notes):
        cleaned = _PAREN_SHOTS_RE.sub("", segment)
        cleaned = _SHOTS_PREFIX_RE.sub("", cleaned)
        cleaned = _SHOTS_SUFFIX_RE.sub("", cleaned)
        cleaned = re.sub(r"\s*,\s*,+", ", ", cleaned)
        cleaned = re.sub(r"\s{2,}", " ", cleaned)
        cleaned = cleaned.strip(" ,;:-")
        if cleaned:
            kept.append(cleaned)
    return " · ".join(kept)


def format_stowed_notes(
    *,
    condition_tag: str | None = None,
    shots_remaining: int | None = None,
    max_shots: int | None = None,
    fallback: str = "",
) -> str:
    """Format readable stowed pack notes for ammo shots and/or artifact condition."""
    parts: list[str] = []
    if shots_remaining is not None and max_shots is not None:
        parts.append(f"Shots: {max(0, int(shots_remaining))}/{max(0, int(max_shots))}")
    elif shots_remaining is not None:
        parts.append(f"Shots: {max(0, int(shots_remaining))}")

    clean_condition = (condition_tag or "").strip()
    if clean_condition:
        if clean_condition.lower().startswith("condition:"):
            parts.append(clean_condition)
        else:
            parts.append(f"Condition: {clean_condition}")

    result = " · ".join(parts) if parts else (fallback or "").strip()
    return result[:_MAX_NOTES_LEN]


def validate_domar_addition(
    current_domars: int,
    delta: int,
    *,
    context: str = "Transaction",
) -> int:
    """Validate and return the resulting Domar balance within purse bounds."""
    new_total = int(current_domars) + int(delta)
    if new_total < 0:
        raise ValueError(f"{context} failed: Domars cannot be negative.")
    if new_total > MAX_CURRENCY_VALUE:
        raise ValueError(
            f"{context} rejected: resulting Domars ({new_total:,}) would exceed "
            f"maximum purse capacity ({MAX_CURRENCY_VALUE:,})."
        )
    return new_total
