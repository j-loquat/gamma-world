"""Pure Python Broken Spindle Shared Haven Locker & Fallen Explorer Rescue Engine.

No FastAPI imports. All public rule functions are pure and non-mutating: they
deep-copy incoming state dicts and ``CharacterSheet`` instances and return
updated copies. Colony persistence lives strictly under
``characters_dir / "_colony" / "shared_haven.json"`` via ``SharedHavenStore``
so ``CharacterStore.glob("*.json")`` remains completely untouched.
"""

from __future__ import annotations

import copy
import json
import os
import time
import uuid
from pathlib import Path
from typing import Any

from app.engine.characters import CharacterSheet, InventoryItem
from app.engine.experience import award_experience
from app.engine.inventory_state import (
    MAX_CURRENCY_VALUE,
    generate_item_uid,
    is_explorer_at_haven,
    resolve_inventory_target,
    validate_domar_addition,
)
from app.engine.solo_campaign import get_active_campaign_modifiers
from app.engine.survival import is_explorer_in_stasis
from app.engine.world_lore import HOMECOMING_VICTORY_SCENE_IMAGE

MAX_LOCKER_SLOTS = 40
MAX_LEDGER_ENTRIES = 20
MAX_JOURNAL_ENTRIES = 120

RESCUE_XP_REWARD = 300
RESCUE_BOUNTY_DOMARS = 120
SAVIOR_TITLE = "Savior of Broken Spindle"

_WATCH_LABELS: dict[int, str] = {
    1: "Dawn",
    2: "Morning",
    3: "Midday",
    4: "Afternoon",
    5: "Dusk",
    6: "Night",
}


class SharedHavenConflictError(ValueError):
    """Raised on stale locker_revision, missing/resolved locker items, or beacon conflicts."""


def default_shared_haven_state() -> dict[str, Any]:
    """Return a clean baseline colony shared-haven state payload."""
    return {
        "schema_version": 1,
        "locker_revision": 0,
        "domars": 0,
        "items": [],
        "distress_beacons": [],
        "recent_transfers": [],
    }


def _normalize_state(raw: Any) -> dict[str, Any]:
    base = default_shared_haven_state()
    if not isinstance(raw, dict):
        return base
    try:
        rev = max(0, int(raw.get("locker_revision", 0) or 0))
    except (TypeError, ValueError):
        rev = 0
    try:
        domars = max(0, min(MAX_CURRENCY_VALUE, int(raw.get("domars", 0) or 0)))
    except (TypeError, ValueError):
        domars = 0
    items = [
        copy.deepcopy(entry)
        for entry in (raw.get("items") or [])
        if isinstance(entry, dict) and int(entry.get("quantity", 0) or 0) > 0
    ]
    beacons = [
        copy.deepcopy(entry)
        for entry in (raw.get("distress_beacons") or [])
        if isinstance(entry, dict) and str(entry.get("beacon_id") or "").strip()
    ]
    transfers = [
        copy.deepcopy(entry)
        for entry in (raw.get("recent_transfers") or [])
        if isinstance(entry, dict)
    ][:MAX_LEDGER_ENTRIES]
    return {
        "schema_version": 1,
        "locker_revision": rev,
        "domars": domars,
        "items": items,
        "distress_beacons": beacons,
        "recent_transfers": transfers,
    }


def _atomic_write_json(target: Path, payload: dict[str, Any]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
    tmp_name = f".{target.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
    tmp_path = target.parent / tmp_name
    try:
        tmp_path.write_bytes(encoded)
        last_err: PermissionError | None = None
        for attempt in range(6):
            try:
                os.replace(tmp_path, target)
                last_err = None
                break
            except PermissionError as exc:
                last_err = exc
                time.sleep(0.025 * (attempt + 1))
        if last_err is not None:
            raise last_err
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


class SharedHavenStore:
    """Atomic JSON persistence for the colony-wide Broken Spindle Shared Locker & SOS Beacons."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> dict[str, Any]:
        """Load and normalize colony state; returns defaults without creating disk files."""
        if not self.path.is_file():
            return default_shared_haven_state()
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        return _normalize_state(raw)

    def save(self, state: dict[str, Any]) -> dict[str, Any]:
        """Normalize and atomically persist colony state, creating parent directories as needed."""
        normalized = _normalize_state(state)
        _atomic_write_json(self.path, normalized)
        return copy.deepcopy(normalized)


def _is_explorer_fallen(character: CharacterSheet) -> bool:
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


def _require_at_haven(character: CharacterSheet) -> None:
    if not is_explorer_at_haven(character):
        raise ValueError(
            "You must be at Haven Outpost to access the Broken Spindle Shared Locker."
        )


def _check_locker_revision(
    state: dict[str, Any],
    expected_locker_revision: int | None,
) -> None:
    if expected_locker_revision is not None and int(state["locker_revision"]) != int(
        expected_locker_revision
    ):
        raise SharedHavenConflictError(
            "Shared locker changed since this view loaded (stale locker_revision). "
            "Refresh and try again."
        )


def _is_plain_stackable_supply(
    *,
    name: str,
    notes: str,
    catalog_id: str,
    shots_remaining: int | None,
    max_shots: int | None,
    item_condition: str,
    relic_artifact_id: str,
    relic_condition: str,
    relic_chart: str,
    relic_examined: bool,
) -> bool:
    """Only plain non-relic, non-shot-tracked, unconditioned identical-note supplies may stack."""
    low_name = (name or "").strip().lower()
    if (
        relic_artifact_id
        or relic_condition
        or relic_chart
        or relic_examined
        or low_name.startswith("unidentified ancient relic")
    ):
        return False
    if shots_remaining is not None or max_shots is not None:
        return False
    if (item_condition or "").strip():
        return False
    del notes, catalog_id
    return True


def _append_ledger(
    state: dict[str, Any],
    *,
    action: str,
    char_id: str,
    char_name: str,
    summary: str,
    timestamp: int | None = None,
) -> None:
    now = int(time.time()) if timestamp is None else int(timestamp)
    entry: dict[str, Any] = {
        "id": f"ldg-{uuid.uuid4().hex[:8]}",
        "action": str(action),
        "char_id": str(char_id or ""),
        "char_name": str(char_name or "Explorer"),
        "summary": str(summary),
        "timestamp": now,
    }
    state["recent_transfers"] = [entry, *state["recent_transfers"]][:MAX_LEDGER_ENTRIES]


def _prepend_journal(
    character: CharacterSheet,
    *,
    day: int,
    watch: int,
    hex_coord: str,
    terrain: str,
    event_type: str,
    title: str,
    flavor: str,
    mechanics: str,
) -> list[dict[str, Any]]:
    existing = copy.deepcopy(character.campaign_journal or [])
    entry: dict[str, Any] = {
        "id": f"jrnl-{uuid.uuid4().hex[:8]}",
        "day": int(day),
        "watch": int(watch),
        "watch_label": _WATCH_LABELS.get(int(watch), "Morning"),
        "hex_coord": str(hex_coord),
        "terrain": str(terrain),
        "event_type": str(event_type),
        "title": str(title),
        "flavor": str(flavor),
        "mechanics": str(mechanics),
    }
    return [entry, *existing][:MAX_JOURNAL_ENTRIES]


def deposit_item_to_locker(
    locker_state: dict[str, Any],
    character: CharacterSheet,
    *,
    item_uid: str | None = None,
    inventory_index: int | None = None,
    quantity: int = 1,
    expected_inventory_revision: int | None = None,
    expected_locker_revision: int | None = None,
) -> tuple[dict[str, Any], dict[str, Any], CharacterSheet]:
    """Transfer an item (preserving all shot/condition/relic lock fields) from pack to shared locker."""
    state = _normalize_state(locker_state)
    _require_at_haven(character)
    _check_locker_revision(state, expected_locker_revision)

    qty = int(quantity)
    if qty < 1:
        raise ValueError("Deposit quantity must be at least 1.")

    target_idx = resolve_inventory_target(
        character,
        inventory_index=inventory_index,
        item_uid=item_uid,
        expected_revision=expected_inventory_revision,
    )
    src = character.inventory[target_idx]
    if src.quantity < qty:
        raise ValueError(
            f"Cannot deposit {qty}x {src.name}: explorer only carries {src.quantity}."
        )

    can_stack = _is_plain_stackable_supply(
        name=src.name,
        notes=src.notes,
        catalog_id=src.catalog_id,
        shots_remaining=src.shots_remaining,
        max_shots=src.max_shots,
        item_condition=src.item_condition,
        relic_artifact_id=src.relic_artifact_id,
        relic_condition=src.relic_condition,
        relic_chart=src.relic_chart,
        relic_examined=bool(src.relic_examined),
    )

    now = int(time.time())
    char_id = character.id or ""
    char_name = character.name or "Explorer"
    stored_item: dict[str, Any] | None = None

    if can_stack:
        src_name_low = src.name.strip().lower()
        src_notes = src.notes.strip()
        src_cat = (src.catalog_id or "").strip()
        for existing in state["items"]:
            ex_stackable = _is_plain_stackable_supply(
                name=str(existing.get("name") or ""),
                notes=str(existing.get("notes") or ""),
                catalog_id=str(existing.get("catalog_id") or ""),
                shots_remaining=existing.get("shots_remaining"),
                max_shots=existing.get("max_shots"),
                item_condition=str(existing.get("item_condition") or ""),
                relic_artifact_id=str(existing.get("relic_artifact_id") or ""),
                relic_condition=str(existing.get("relic_condition") or ""),
                relic_chart=str(existing.get("relic_chart") or ""),
                relic_examined=bool(existing.get("relic_examined", False)),
            )
            if not ex_stackable:
                continue
            if (
                str(existing.get("name") or "").strip().lower() == src_name_low
                and str(existing.get("notes") or "").strip() == src_notes
                and str(existing.get("catalog_id") or "").strip() == src_cat
            ):
                existing["quantity"] = int(existing.get("quantity", 0)) + qty
                existing["deposited_by_id"] = char_id
                existing["deposited_by_name"] = char_name
                existing["deposited_at"] = now
                stored_item = copy.deepcopy(existing)
                break

    if stored_item is None:
        if len(state["items"]) >= MAX_LOCKER_SLOTS:
            raise ValueError(
                f"Broken Spindle Shared Locker is full ({MAX_LOCKER_SLOTS}/{MAX_LOCKER_SLOTS} slots)."
            )
        new_entry: dict[str, Any] = {
            "locker_item_uid": f"lck-{uuid.uuid4().hex[:10]}",
            "name": src.name,
            "quantity": qty,
            "notes": src.notes,
            "catalog_id": src.catalog_id,
            "shots_remaining": src.shots_remaining,
            "max_shots": src.max_shots,
            "item_condition": src.item_condition,
            "relic_artifact_id": src.relic_artifact_id,
            "relic_condition": src.relic_condition,
            "relic_chart": src.relic_chart,
            "relic_examined": bool(src.relic_examined),
            "deposited_by_id": char_id,
            "deposited_by_name": char_name,
            "deposited_at": now,
        }
        state["items"].append(new_entry)
        stored_item = copy.deepcopy(new_entry)

    updated_inv = [entry.model_copy() for entry in character.inventory]
    remaining = src.quantity - qty
    if remaining <= 0:
        del updated_inv[target_idx]
    else:
        updated_inv[target_idx] = src.model_copy(update={"quantity": remaining})

    next_inv_rev = int(character.inventory_revision) + 1
    updated_char = character.model_copy(
        deep=True,
        update={
            "inventory": updated_inv,
            "inventory_revision": next_inv_rev,
        },
    )

    state["locker_revision"] = int(state["locker_revision"]) + 1
    summary = f"{char_name} deposited {qty}x {src.name} into the Shared Locker."
    _append_ledger(
        state,
        action="deposit_item",
        char_id=char_id,
        char_name=char_name,
        summary=summary,
        timestamp=now,
    )
    result = {
        "action": "deposit_item",
        "item": stored_item,
        "quantity": qty,
        "locker_revision": int(state["locker_revision"]),
        "inventory_revision": next_inv_rev,
        "summary": summary,
    }
    return result, state, updated_char


def withdraw_item_from_locker(
    locker_state: dict[str, Any],
    character: CharacterSheet,
    *,
    locker_item_uid: str,
    quantity: int = 1,
    expected_locker_revision: int | None = None,
) -> tuple[dict[str, Any], dict[str, Any], CharacterSheet]:
    """Withdraw an item from the shared locker into explorer pack with exact field fidelity."""
    state = _normalize_state(locker_state)
    _require_at_haven(character)
    _check_locker_revision(state, expected_locker_revision)

    qty = int(quantity)
    if qty < 1:
        raise ValueError("Withdraw quantity must be at least 1.")

    cleaned_uid = (locker_item_uid or "").strip()
    target_idx: int | None = None
    for idx, entry in enumerate(state["items"]):
        if str(entry.get("locker_item_uid") or "").strip() == cleaned_uid:
            target_idx = idx
            break
    if target_idx is None:
        raise SharedHavenConflictError(
            "That item is no longer in the Broken Spindle Shared Locker "
            "(it may have already been withdrawn). Refresh and try again."
        )

    entry = state["items"][target_idx]
    avail_qty = int(entry.get("quantity", 0) or 0)
    if avail_qty < qty:
        raise ValueError(
            f"Cannot withdraw {qty}x {entry.get('name', 'item')}: locker only holds {avail_qty}."
        )

    item_name = str(entry.get("name") or "Item")[:160]
    item_notes = str(entry.get("notes") or "")[:500]
    item_catalog = str(entry.get("catalog_id") or "")[:120]
    shots_rem = entry.get("shots_remaining")
    max_shots = entry.get("max_shots")
    item_cond = str(entry.get("item_condition") or "")[:80]
    relic_art_id = str(entry.get("relic_artifact_id") or "")[:120]
    relic_cond = str(entry.get("relic_condition") or "")[:80]
    relic_chart = str(entry.get("relic_chart") or "")[:8]
    relic_exam = bool(entry.get("relic_examined", False))

    can_stack = _is_plain_stackable_supply(
        name=item_name,
        notes=item_notes,
        catalog_id=item_catalog,
        shots_remaining=shots_rem,
        max_shots=max_shots,
        item_condition=item_cond,
        relic_artifact_id=relic_art_id,
        relic_condition=relic_cond,
        relic_chart=relic_chart,
        relic_examined=relic_exam,
    )

    updated_inv = [it.model_copy() for it in character.inventory]
    withdrawn_inv_item: InventoryItem | None = None

    if can_stack:
        low_name = item_name.strip().lower()
        clean_notes = item_notes.strip()
        clean_cat = item_catalog.strip()
        for idx, existing in enumerate(updated_inv):
            ex_stackable = _is_plain_stackable_supply(
                name=existing.name,
                notes=existing.notes,
                catalog_id=existing.catalog_id,
                shots_remaining=existing.shots_remaining,
                max_shots=existing.max_shots,
                item_condition=existing.item_condition,
                relic_artifact_id=existing.relic_artifact_id,
                relic_condition=existing.relic_condition,
                relic_chart=existing.relic_chart,
                relic_examined=bool(existing.relic_examined),
            )
            if not ex_stackable:
                continue
            if (
                existing.name.strip().lower() == low_name
                and existing.notes.strip() == clean_notes
                and (existing.catalog_id or "").strip() == clean_cat
            ):
                withdrawn_inv_item = existing.model_copy(
                    update={"quantity": existing.quantity + qty}
                )
                updated_inv[idx] = withdrawn_inv_item
                break

    if withdrawn_inv_item is None:
        existing_uids = {it.item_uid for it in updated_inv if it.item_uid}
        fresh_uid = generate_item_uid("inv")
        while fresh_uid in existing_uids:
            fresh_uid = generate_item_uid("inv")
        withdrawn_inv_item = InventoryItem(
            name=item_name,
            quantity=qty,
            notes=item_notes,
            catalog_id=item_catalog,
            shots_remaining=shots_rem,
            max_shots=max_shots,
            item_condition=item_cond,
            relic_artifact_id=relic_art_id,
            relic_condition=relic_cond,
            relic_chart=relic_chart,
            relic_examined=relic_exam,
            item_uid=fresh_uid[:64],
        )
        updated_inv.append(withdrawn_inv_item)

    remaining = avail_qty - qty
    if remaining <= 0:
        del state["items"][target_idx]
    else:
        entry["quantity"] = remaining

    next_inv_rev = int(character.inventory_revision) + 1
    updated_char = character.model_copy(
        deep=True,
        update={
            "inventory": updated_inv,
            "inventory_revision": next_inv_rev,
        },
    )

    state["locker_revision"] = int(state["locker_revision"]) + 1
    char_id = character.id or ""
    char_name = character.name or "Explorer"
    summary = f"{char_name} withdrew {qty}x {item_name} from the Shared Locker."
    _append_ledger(
        state,
        action="withdraw_item",
        char_id=char_id,
        char_name=char_name,
        summary=summary,
    )
    result = {
        "action": "withdraw_item",
        "item": withdrawn_inv_item.model_dump(mode="json"),
        "quantity": qty,
        "locker_revision": int(state["locker_revision"]),
        "inventory_revision": next_inv_rev,
        "summary": summary,
    }
    return result, state, updated_char


def transfer_locker_domars(
    locker_state: dict[str, Any],
    character: CharacterSheet,
    *,
    direction: str,
    amount: int,
    expected_locker_revision: int | None = None,
) -> tuple[dict[str, Any], dict[str, Any], CharacterSheet]:
    """Deposit or withdraw Domars between an explorer's purse and the colony locker treasury."""
    state = _normalize_state(locker_state)
    _require_at_haven(character)
    _check_locker_revision(state, expected_locker_revision)

    dir_norm = (direction or "").strip().lower()
    if dir_norm not in ("deposit", "withdraw"):
        raise ValueError(f"Unsupported transfer direction {direction!r}; expected deposit or withdraw.")

    amt = int(amount)
    if amt < 1:
        raise ValueError("Transfer amount must be at least 1 Domar.")

    char_domars = int(character.domars)
    locker_domars = int(state["domars"])

    if dir_norm == "deposit":
        if char_domars < amt:
            raise ValueError(
                f"Insufficient Domars: explorer carries {char_domars}, cannot deposit {amt}."
            )
        new_locker_domars = validate_domar_addition(
            locker_domars, amt, context="Colony locker deposit"
        )
        new_char_domars = char_domars - amt
        summary = f"{character.name or 'Explorer'} deposited {amt} Domars into the Colony Treasury."
    else:
        if locker_domars < amt:
            raise ValueError(
                f"Insufficient Colony Treasury funds: locker holds {locker_domars}, cannot withdraw {amt}."
            )
        new_char_domars = validate_domar_addition(
            char_domars, amt, context="Colony locker withdrawal"
        )
        new_locker_domars = locker_domars - amt
        summary = f"{character.name or 'Explorer'} withdrew {amt} Domars from the Colony Treasury."

    state["domars"] = new_locker_domars
    state["locker_revision"] = int(state["locker_revision"]) + 1
    _append_ledger(
        state,
        action=f"domars_{dir_norm}",
        char_id=character.id or "",
        char_name=character.name or "Explorer",
        summary=summary,
    )
    updated_char = character.model_copy(deep=True, update={"domars": new_char_domars})
    result = {
        "action": f"domars_{dir_norm}",
        "direction": dir_norm,
        "amount": amt,
        "locker_domars": new_locker_domars,
        "explorer_domars": new_char_domars,
        "locker_revision": int(state["locker_revision"]),
        "summary": summary,
    }
    return result, state, updated_char


def drop_distress_beacon(
    locker_state: dict[str, Any],
    character: CharacterSheet,
) -> tuple[dict[str, Any], dict[str, Any], CharacterSheet]:
    """Emit an idempotent SOS distress beacon locking a fallen or stasis explorer's sector & hex."""
    state = _normalize_state(locker_state)
    if not isinstance(character.expedition_state, dict):
        raise ValueError(
            "An active expedition is required to drop an SOS distress beacon."
        )
    if not (_is_explorer_fallen(character) or is_explorer_in_stasis(character)):
        raise ValueError(
            "Only a fallen or stasis-locked explorer in the field may drop an SOS distress beacon."
        )

    char_id = character.id or ""
    char_name = character.name or "Explorer"
    exp = copy.deepcopy(character.expedition_state)

    for existing in state["distress_beacons"]:
        if existing.get("fallen_char_id") == char_id and existing.get("status") in (
            "active",
            "rescue_in_progress",
        ):
            exp["distress_beacon_id"] = str(existing["beacon_id"])
            updated_char = character.model_copy(deep=True, update={"expedition_state": exp})
            return (
                {
                    "beacon": copy.deepcopy(existing),
                    "already_active": True,
                    "locker_revision": int(state["locker_revision"]),
                    "summary": (
                        f"SOS Distress Beacon {existing['beacon_id']} is already broadcasting "
                        f"from {existing['sector_name']} {existing['hex_coord']}."
                    ),
                },
                state,
                updated_char,
            )

    sector_id = str(exp.get("sector_id") or "")
    sector_name = str(exp.get("sector_name") or "Unknown Sector")
    seed = int(exp.get("seed") or 1978)
    target_q = int(exp.get("current_q", 0))
    target_r = int(exp.get("current_r", 0))
    hex_coord = f"({target_q}, {target_r})"

    terrain = "clear"
    landmark_name = "Wasteland Sector"
    for hx in exp.get("hexes") or []:
        if not isinstance(hx, dict):
            continue
        if int(hx.get("q", 999)) == target_q and int(hx.get("r", 999)) == target_r:
            terrain = str(hx.get("terrain") or "clear")
            landmark_name = str(
                hx.get("landmark_name") or hx.get("poi_label") or terrain.replace("_", " ").title()
            )
            break

    threat_slug = "badder"
    threat_name = "Badder"
    pending = exp.get("pending_event")
    if isinstance(pending, dict):
        enc = pending.get("encounter") if isinstance(pending.get("encounter"), dict) else {}
        cand_slug = str(pending.get("creature_slug") or enc.get("creature_slug") or "").strip()
        if cand_slug:
            threat_slug = cand_slug
            threat_name = str(
                pending.get("creature_name")
                or enc.get("creature_name")
                or pending.get("target_name")
                or cand_slug.replace("-", " ").title()
            )

    now = int(time.time())
    beacon_id = f"sos-{uuid.uuid4().hex[:10]}"
    beacon: dict[str, Any] = {
        "beacon_id": beacon_id,
        "status": "active",
        "fallen_char_id": char_id,
        "fallen_char_name": char_name,
        "fallen_portrait_url": character.portrait_url,
        "sector_id": sector_id,
        "sector_name": sector_name,
        "seed": seed,
        "target_q": target_q,
        "target_r": target_r,
        "hex_coord": hex_coord,
        "terrain": terrain,
        "landmark_name": landmark_name,
        "threat_creature_slug": threat_slug,
        "threat_creature_name": threat_name,
        "rescuer_char_id": None,
        "rescuer_char_name": None,
        "dropped_at": now,
        "rescued_at": None,
    }
    state["distress_beacons"].append(beacon)
    state["locker_revision"] = int(state["locker_revision"]) + 1
    exp["distress_beacon_id"] = beacon_id

    summary = (
        f"{char_name} triggered SOS Distress Beacon from {sector_name} {hex_coord} "
        f"({landmark_name})."
    )
    _append_ledger(
        state,
        action="drop_beacon",
        char_id=char_id,
        char_name=char_name,
        summary=summary,
        timestamp=now,
    )
    updated_char = character.model_copy(deep=True, update={"expedition_state": exp})
    return (
        {
            "beacon": copy.deepcopy(beacon),
            "already_active": False,
            "locker_revision": int(state["locker_revision"]),
            "summary": summary,
        },
        state,
        updated_char,
    )


def cancel_distress_beacon(
    locker_state: dict[str, Any],
    character_id: str,
) -> tuple[bool, dict[str, Any]]:
    """Cancel any active or in-progress SOS distress beacons owned by ``character_id``."""
    state = _normalize_state(locker_state)
    target_id = str(character_id or "").strip()
    if not target_id:
        return False, state

    cancelled_any = False
    now = int(time.time())
    cancelled_name = "Explorer"
    for beacon in state["distress_beacons"]:
        if beacon.get("fallen_char_id") == target_id and beacon.get("status") in (
            "active",
            "rescue_in_progress",
        ):
            beacon["status"] = "cancelled"
            beacon["cancelled_at"] = now
            cancelled_name = str(beacon.get("fallen_char_name") or cancelled_name)
            cancelled_any = True

    if cancelled_any:
        state["locker_revision"] = int(state["locker_revision"]) + 1
        _append_ledger(
            state,
            action="cancel_beacon",
            char_id=target_id,
            char_name=cancelled_name,
            summary=f"{cancelled_name}'s SOS Distress Beacon was cancelled.",
            timestamp=now,
        )
    return cancelled_any, state


def mark_beacon_rescue_started(
    locker_state: dict[str, Any],
    beacon_id: str,
    rescuer: CharacterSheet,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Validate and mark an active SOS beacon as rescue_in_progress by ``rescuer``."""
    state = _normalize_state(locker_state)
    cleaned_id = str(beacon_id or "").strip()
    beacon = next(
        (b for b in state["distress_beacons"] if str(b.get("beacon_id") or "") == cleaned_id),
        None,
    )
    if beacon is None:
        raise ValueError(f"Distress beacon '{cleaned_id}' not found.")
    if beacon.get("status") not in ("active", "rescue_in_progress"):
        raise SharedHavenConflictError(
            f"Distress beacon '{cleaned_id}' is no longer active (status: {beacon.get('status')})."
        )
    if rescuer.id and rescuer.id == beacon.get("fallen_char_id"):
        raise ValueError("An explorer cannot launch a rescue run for their own distress beacon.")

    now = int(time.time())
    beacon["status"] = "rescue_in_progress"
    beacon["rescuer_char_id"] = rescuer.id or ""
    beacon["rescuer_char_name"] = rescuer.name or "Rescuer"
    state["locker_revision"] = int(state["locker_revision"]) + 1
    _append_ledger(
        state,
        action="rescue_started",
        char_id=rescuer.id or "",
        char_name=rescuer.name or "Rescuer",
        summary=(
            f"{rescuer.name or 'Rescuer'} launched a rescue run for "
            f"{beacon.get('fallen_char_name', 'Explorer')} in {beacon.get('sector_name', 'the wastes')}."
        ),
        timestamp=now,
    )
    return copy.deepcopy(beacon), state


def complete_rescue_extraction(
    locker_state: dict[str, Any],
    rescuer: CharacterSheet,
    fallen_char: CharacterSheet,
    beacon_id: str,
) -> tuple[dict[str, Any], dict[str, Any], CharacterSheet, CharacterSheet]:
    """Restore ``fallen_char`` safely to Haven with 100% gear intact and reward ``rescuer``."""
    state = _normalize_state(locker_state)
    cleaned_id = str(beacon_id or "").strip()
    beacon = next(
        (b for b in state["distress_beacons"] if str(b.get("beacon_id") or "") == cleaned_id),
        None,
    )
    if beacon is None:
        raise ValueError(f"Distress beacon '{cleaned_id}' not found.")
    if beacon.get("status") not in ("active", "rescue_in_progress"):
        raise SharedHavenConflictError(
            f"Distress beacon '{cleaned_id}' has already been resolved (status: {beacon.get('status')})."
        )

    now = int(time.time())
    sector_id = str(beacon.get("sector_id") or "")
    sector_name = str(beacon.get("sector_name") or "the Gamma Sector")
    hex_coord = str(beacon.get("hex_coord") or "(0, 0)")
    terrain = str(beacon.get("terrain") or "clear")
    rescuer_name = rescuer.name or "Rescuer"
    fallen_name = fallen_char.name or "Explorer"

    # 1. Restore fallen_char safely to Haven with 100% of pack, gear, Domars, XP, vehicles, companion.
    fallen_exp = (
        fallen_char.expedition_state
        if isinstance(fallen_char.expedition_state, dict)
        else {}
    )
    fallen_day = max(1, int(fallen_exp.get("day", 1)))
    fallen_watch = max(1, min(6, int(fallen_exp.get("watch", 1))))
    fallen_steps = max(0, int(fallen_exp.get("steps_taken", 0)))

    cleaned_hazards = [
        copy.deepcopy(h)
        for h in (fallen_char.active_hazards or [])
        if isinstance(h, dict)
        and str(h.get("kind") or "").strip().lower() != "stasis"
        and not bool(h.get("fatal"))
        and not bool(h.get("lethal_expired"))
        and str(h.get("note") or "").strip().lower() != "radiation_fatal"
    ]
    stabilized_hp = max(1, int(fallen_char.max_hp * 0.5))
    fallen_haven = (
        copy.deepcopy(fallen_char.haven_state)
        if isinstance(fallen_char.haven_state, dict)
        else {}
    )
    fallen_debrief: dict[str, Any] = {
        "sector_id": sector_id,
        "sector_name": sector_name,
        "outcome": "rescued",
        "had_field_progress": True,
        "days_elapsed": fallen_day,
        "steps_taken": fallen_steps,
        "objective_completed": False,
        "scene_image": HOMECOMING_VICTORY_SCENE_IMAGE,
        "rescued_by_id": rescuer.id or "",
        "rescued_by_name": rescuer_name,
        "hp_current": stabilized_hp,
        "hp_max": int(fallen_char.max_hp),
        "needs_healing": stabilized_hp < int(fallen_char.max_hp),
        "is_fallen": False,
        "acknowledged": False,
        "narrative": f"Rescued from {sector_name} by {rescuer_name}!",
        "summary": (
            f"Rescued from {sector_name} by {rescuer_name}! "
            f"Stabilized at {stabilized_hp}/{fallen_char.max_hp} HP with 100% of pack and gear preserved."
        ),
    }
    fallen_haven["last_debrief"] = fallen_debrief
    fallen_journal = _prepend_journal(
        fallen_char,
        day=fallen_day,
        watch=fallen_watch,
        hex_coord=hex_coord,
        terrain=terrain,
        event_type="rescue",
        title=f"Rescued by {rescuer_name}!",
        flavor=(
            f"{rescuer_name} breached the perimeter in {sector_name} and hauled {fallen_name} "
            "safely back to Broken Spindle."
        ),
        mechanics=fallen_debrief["summary"],
    )
    updated_fallen = fallen_char.model_copy(
        deep=True,
        update={
            "expedition_state": None,
            "active_hazards": cleaned_hazards,
            "current_hp": stabilized_hp,
            "haven_state": fallen_haven,
            "campaign_journal": fallen_journal,
        },
    )

    # 2. Reward rescuer (+300 XP scaled by xp_mult, +120 Domars scaled by domars_mult, permanent title).
    mods = get_active_campaign_modifiers(rescuer)
    xp_raw = round(RESCUE_XP_REWARD * float(mods["xp_mult"]))
    xp_res, updated_rescuer = award_experience(
        rescuer.model_copy(deep=True),
        xp_raw,
        reason=f"Rescued {fallen_name} from {sector_name}",
    )
    xp_awarded = int(xp_res["xp_awarded"])

    bounty_raw = round(RESCUE_BOUNTY_DOMARS * float(mods["domars_mult"]))
    allowed_bounty = min(bounty_raw, max(0, MAX_CURRENCY_VALUE - int(updated_rescuer.domars)))
    new_rescuer_domars = int(updated_rescuer.domars) + allowed_bounty

    titles = list(updated_rescuer.explorer_titles or [])
    if SAVIOR_TITLE not in titles:
        titles.append(SAVIOR_TITLE)

    rescuer_exp = (
        copy.deepcopy(updated_rescuer.expedition_state)
        if isinstance(updated_rescuer.expedition_state, dict)
        else None
    )
    rescuer_day = 1
    rescuer_watch = 1
    if isinstance(rescuer_exp, dict):
        rescuer_day = max(1, int(rescuer_exp.get("day", 1)))
        rescuer_watch = max(1, min(6, int(rescuer_exp.get("watch", 1))))
        if isinstance(rescuer_exp.get("rescue_mission"), dict):
            rescuer_exp["rescue_mission"]["completed"] = True

    rescuer_summary = (
        f"Extracted {fallen_name} from {sector_name}! Colony bounty: +{xp_awarded} XP, "
        f"+{allowed_bounty} Domars, title '{SAVIOR_TITLE}'."
    )
    rescuer_journal = _prepend_journal(
        updated_rescuer,
        day=rescuer_day,
        watch=rescuer_watch,
        hex_coord=hex_coord,
        terrain=terrain,
        event_type="rescue",
        title=f"Rescue Complete: {fallen_name}",
        flavor=(
            f"{rescuer_name} stabilized {fallen_name}'s survival pod in {sector_name} and "
            "beamed extraction clearance to Broken Spindle."
        ),
        mechanics=rescuer_summary,
    )
    updated_rescuer = updated_rescuer.model_copy(
        deep=True,
        update={
            "domars": new_rescuer_domars,
            "explorer_titles": titles,
            "expedition_state": rescuer_exp,
            "campaign_journal": rescuer_journal,
        },
    )

    # 3. Mark beacon rescued and log colony ledger.
    beacon["status"] = "rescued"
    beacon["rescuer_char_id"] = updated_rescuer.id or ""
    beacon["rescuer_char_name"] = rescuer_name
    beacon["rescued_at"] = now
    state["locker_revision"] = int(state["locker_revision"]) + 1
    _append_ledger(
        state,
        action="rescue_completed",
        char_id=updated_rescuer.id or "",
        char_name=rescuer_name,
        summary=(
            f"{rescuer_name} rescued {fallen_name} from {sector_name} "
            f"(+{xp_awarded} XP, +{allowed_bounty} Domars)."
        ),
        timestamp=now,
    )

    outcome: dict[str, Any] = {
        "beacon_id": cleaned_id,
        "status": "rescued",
        "fallen_char_id": fallen_char.id or "",
        "fallen_char_name": fallen_name,
        "fallen_stabilized_hp": stabilized_hp,
        "rescuer_char_id": updated_rescuer.id or "",
        "rescuer_char_name": rescuer_name,
        "sector_name": sector_name,
        "xp_awarded": xp_awarded,
        "domars_awarded": allowed_bounty,
        "title_awarded": SAVIOR_TITLE,
        "locker_revision": int(state["locker_revision"]),
        "summary": rescuer_summary,
    }
    return outcome, state, updated_rescuer, updated_fallen


def build_shared_haven_view(
    locker_state: dict[str, Any],
    character: CharacterSheet | None = None,
) -> dict[str, Any]:
    """Return a clean UI/API snapshot of the Broken Spindle Shared Locker & SOS Beacons."""
    state = _normalize_state(locker_state)
    active_beacons = [
        copy.deepcopy(b)
        for b in state["distress_beacons"]
        if b.get("status") in ("active", "rescue_in_progress")
    ]
    if character is not None:
        char_id = character.id or ""
        rescue_eligible_beacons = [
            copy.deepcopy(b) for b in active_beacons if b.get("fallen_char_id") != char_id
        ]
        my_active_beacon = next(
            (copy.deepcopy(b) for b in active_beacons if b.get("fallen_char_id") == char_id),
            None,
        )
        at_haven = is_explorer_at_haven(character)
        can_drop_beacon = bool(
            isinstance(character.expedition_state, dict)
            and (_is_explorer_fallen(character) or is_explorer_in_stasis(character))
            and my_active_beacon is None
        )
    else:
        rescue_eligible_beacons = copy.deepcopy(active_beacons)
        my_active_beacon = None
        at_haven = True
        can_drop_beacon = False

    return {
        "schema_version": 1,
        "locker_revision": int(state["locker_revision"]),
        "domars": int(state["domars"]),
        "items": copy.deepcopy(state["items"]),
        "slot_count": len(state["items"]),
        "max_slots": MAX_LOCKER_SLOTS,
        "active_beacons": active_beacons,
        "rescue_eligible_beacons": rescue_eligible_beacons,
        "my_active_beacon": my_active_beacon,
        "recent_transfers": copy.deepcopy(state["recent_transfers"]),
        "at_haven": at_haven,
        "can_drop_beacon": can_drop_beacon,
    }
