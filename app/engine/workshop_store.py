"""Atomic JSON persistence for playable Workshop creatures, robots, and explorer companions."""

from __future__ import annotations

import copy
import json
import os
import re
import time
import uuid
from pathlib import Path
from typing import Any

from slugify import slugify

from app.engine.characters import CharacterSheet
from app.engine.data_store import GameData
from app.engine.workshop import (
    DEFAULT_ROBOT_IMAGE_URL,
    build_combat_creature_from_mutant,
    build_combat_creature_from_robot,
    evaluate_robot_clearance,
    get_active_companion_robot,
    get_latest_companion_robot,
    normalize_companion_robot,
)

MAX_WORKSHOP_SLUG_LEN = 96
SAFE_WORKSHOP_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_LEADING_INT_RE = re.compile(r"^\s*(\d+)")


def validate_workshop_slug(slug: str) -> str:
    """Validate a workshop creature/robot slug against a strict allowlist regex."""
    if (
        not isinstance(slug, str)
        or not slug
        or len(slug) > MAX_WORKSHOP_SLUG_LEN
        or not SAFE_WORKSHOP_SLUG_RE.match(slug)
    ):
        raise ValueError(f"Invalid workshop slug: {slug!r}")
    return slug


def _atomic_write_json(target: Path, payload: dict[str, Any]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_name = f".{target.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
    tmp_path = target.parent / tmp_name
    encoded = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
    try:
        tmp_path.write_bytes(encoded)
        os.replace(tmp_path, target)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def _generate_unique_slug(name: str, fallback: str = "creation") -> str:
    base_slug = slugify(name or fallback)[:64] or fallback
    short_hex = uuid.uuid4().hex[:6]
    candidate = f"custom-{base_slug}-{short_hex}"
    if len(candidate) > MAX_WORKSHOP_SLUG_LEN:
        trim_len = MAX_WORKSHOP_SLUG_LEN - len("custom-") - len(short_hex) - 1
        trimmed_base = base_slug[:trim_len].rstrip("-") or fallback
        candidate = f"custom-{trimmed_base}-{short_hex}"
    return validate_workshop_slug(candidate)


def is_robot_destroyed(entry: dict[str, Any] | None) -> bool:
    """Return True if a robot or companion record is permanently destroyed."""
    if not isinstance(entry, dict):
        return False
    if str(entry.get("status") or "").strip().lower() == "destroyed":
        return True
    raw_hp = entry.get("current_hp")
    if raw_hp is not None:
        try:
            if int(raw_hp) <= 0:
                return True
        except (TypeError, ValueError):
            pass
    return False


def _parse_int_prefix(value: Any, default: int) -> int:
    if isinstance(value, int):
        return value
    match = _LEADING_INT_RE.match(str(value or ""))
    return int(match.group(1)) if match else default


class WorkshopStore:
    """Persistent JSON store for saved custom mutant creatures and robotic units."""

    def __init__(self, workshop_dir: Path) -> None:
        self.workshop_dir = workshop_dir

    def _safe_entry_path(self, slug: str) -> Path:
        safe_slug = validate_workshop_slug(slug)
        resolved_base = self.workshop_dir.resolve()
        candidate = (resolved_base / f"{safe_slug}.json").resolve()
        try:
            candidate.relative_to(resolved_base)
        except ValueError as exc:
            raise ValueError("Workshop entry path escapes workshop directory.") from exc
        return candidate

    def list_creatures(self, kind: str | None = None) -> list[dict[str, Any]]:
        """Return saved custom mutant creatures and/or robots sorted newest-first."""
        kind_norm = (kind or "").strip().lower()
        if kind_norm and kind_norm not in ("mutant_creature", "robot"):
            raise ValueError(
                f"Invalid workshop kind {kind!r}; expected 'mutant_creature' or 'robot'."
            )

        if not self.workshop_dir.is_dir():
            return []

        items: list[dict[str, Any]] = []
        for path in sorted(self.workshop_dir.glob("*.json")):
            stem = path.stem
            if len(stem) > MAX_WORKSHOP_SLUG_LEN or not SAFE_WORKSHOP_SLUG_RE.match(stem):
                continue
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if not isinstance(raw, dict):
                continue
            if kind_norm and str(raw.get("workshop_kind", "")).lower() != kind_norm:
                continue
            items.append(raw)

        items.sort(
            key=lambda item: (
                float(item.get("saved_at") or item.get("updated_at") or item.get("created_at") or 0),
                str(item.get("name", "")).lower(),
            ),
            reverse=True,
        )
        return items

    def get_creature(self, slug: str) -> dict[str, Any] | None:
        """Return a saved combat-ready workshop creation by slug, or None if missing."""
        path = self._safe_entry_path(slug)
        if not path.is_file():
            return None
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else None

    def save_mutant_creature(
        self,
        mutant_data: dict[str, Any],
        custom_name: str | None = None,
    ) -> dict[str, Any]:
        """Convert and atomically persist a generated mutant creature for Combat Arena use."""
        if not isinstance(mutant_data, dict):
            raise ValueError("mutant_data must be a JSON object.")

        payload = copy.deepcopy(mutant_data)
        override = (custom_name or "").strip()
        if override:
            payload["name"] = override

        display_name = str(payload.get("name") or payload.get("base_species") or "mutant").strip()
        slug = _generate_unique_slug(display_name, fallback="mutant")
        entry = build_combat_creature_from_mutant(payload, slug=slug)
        now_float = time.time()
        now_int = int(now_float)
        entry["created_at"] = now_int
        entry["updated_at"] = now_int
        entry["saved_at"] = now_float

        _atomic_write_json(self._safe_entry_path(slug), entry)
        return entry

    def save_robot(
        self,
        robot_data: dict[str, Any],
        custom_name: str | None = None,
    ) -> dict[str, Any]:
        """Convert and atomically persist a custom or official robotic unit."""
        if not isinstance(robot_data, dict):
            raise ValueError("robot_data must be a JSON object.")

        payload = copy.deepcopy(robot_data)
        override = (custom_name or "").strip()
        if override:
            payload["name"] = override

        display_name = str(payload.get("name") or "robot").strip()
        slug = _generate_unique_slug(display_name, fallback="robot")
        entry = build_combat_creature_from_robot(payload, slug=slug)
        now_float = time.time()
        now_int = int(now_float)
        entry["created_at"] = now_int
        entry["updated_at"] = now_int
        entry["saved_at"] = now_float

        _atomic_write_json(self._safe_entry_path(slug), entry)
        return entry

    def delete_creature(self, slug: str) -> bool:
        """Delete a saved workshop creation by slug. Returns True if removed, False if absent."""
        path = self._safe_entry_path(slug)
        if not path.is_file():
            return False
        path.unlink()
        return True

    def update_robot_companion_state(
        self,
        slug: str,
        companion_state: dict[str, Any],
        *,
        assigned_char_id: str | None = None,
        clear_assignment: bool = False,
    ) -> dict[str, Any] | None:
        """Persist a companion robot's battle state onto its saved Workshop robot JSON record."""
        existing = self.get_creature(slug)
        if existing is None or existing.get("workshop_kind") != "robot":
            return None

        comp = normalize_companion_robot(companion_state)
        existing_destroyed = is_robot_destroyed(existing)
        incoming_destroyed = comp["status"] == "destroyed" or int(comp["current_hp"]) <= 0
        updated = copy.deepcopy(existing)
        updated["kills"] = max(int(existing.get("kills") or 0), int(comp["kills"]))

        if existing_destroyed or incoming_destroyed:
            max_hp = max(
                1,
                int(existing.get("max_hp") or comp["max_hp"])
                if existing_destroyed
                else int(comp["max_hp"]),
            )
            quarter_thresh = max(1, int(comp.get("quarter_hp_threshold") or max(1, max_hp // 4)))
            updated["current_hp"] = 0
            updated["hit_points"] = 0
            updated["max_hp"] = max_hp
            updated["energy_screen_hp"] = 0
            updated["energy_screen_max_hp"] = (
                int(existing.get("energy_screen_max_hp"))
                if existing_destroyed and existing.get("energy_screen_max_hp") is not None
                else int(comp["energy_screen_max_hp"])
            )
            updated["status"] = "destroyed"
            updated["degradation_tier"] = min(3, max_hp // quarter_thresh)
            if existing_destroyed and existing.get("destroyed_at") is not None:
                updated["destroyed_at"] = int(existing["destroyed_at"])
            elif comp.get("destroyed_at") is not None:
                updated["destroyed_at"] = int(comp["destroyed_at"])
            elif existing.get("destroyed_at") is not None:
                updated["destroyed_at"] = int(existing["destroyed_at"])
            else:
                updated["destroyed_at"] = int(time.time())
            updated["assigned_char_id"] = None
        else:
            max_hp = int(comp["max_hp"])
            current_hp = int(comp["current_hp"])
            quarter_thresh = max(1, int(comp.get("quarter_hp_threshold") or max(1, max_hp // 4)))
            degradation_tier = min(3, max(0, max_hp - current_hp) // quarter_thresh)
            updated["current_hp"] = current_hp
            updated["hit_points"] = current_hp
            updated["max_hp"] = max_hp
            updated["energy_screen_hp"] = int(comp["energy_screen_hp"])
            updated["energy_screen_max_hp"] = int(comp["energy_screen_max_hp"])
            updated["status"] = str(comp["status"])
            updated["degradation_tier"] = degradation_tier
            if clear_assignment:
                updated["assigned_char_id"] = None
            elif assigned_char_id is not None:
                clean_owner = assigned_char_id.strip()
                updated["assigned_char_id"] = clean_owner or None

        updated["updated_at"] = int(time.time())

        _atomic_write_json(self._safe_entry_path(slug), updated)
        return updated


def assign_robot_to_character(
    character: CharacterSheet,
    robot_entry: dict[str, Any],
) -> tuple[dict[str, Any], CharacterSheet]:
    """Attach or update a robotic companion on an explorer's CharacterSheet (1 active limit)."""
    if not isinstance(robot_entry, dict):
        raise ValueError("robot_entry must be a dictionary.")

    entry_raw_status = str(robot_entry.get("status") or "").strip().lower()
    entry_has_explicit_hp = robot_entry.get("current_hp") is not None
    if entry_raw_status == "destroyed" or (
        entry_has_explicit_hp and int(robot_entry["current_hp"]) <= 0
    ):
        raise ValueError("This robotic unit was destroyed and cannot be redeployed.")

    # Detect pre-built companion robot record (e.g. from roll_companion_robot)
    is_companion_record = (
        isinstance(robot_entry.get("attacks"), list)
        and isinstance(robot_entry.get("features"), list)
        and robot_entry.get("max_hp") is not None
        and robot_entry.get("workshop_kind") != "robot"
    )

    if is_companion_record:
        raw_slug = str(robot_entry.get("slug") or robot_entry.get("id") or "").strip().lower()
        try:
            slug = validate_workshop_slug(raw_slug)
        except ValueError:
            slug = _generate_unique_slug(str(robot_entry.get("name") or "companion"), fallback="companion")
        companion_base = normalize_companion_robot({**robot_entry, "id": slug, "slug": slug})
        if companion_base["status"] == "destroyed" or companion_base["current_hp"] <= 0:
            raise ValueError("This robotic unit was destroyed and cannot be redeployed.")
        companion_base["clearance"] = evaluate_robot_clearance(
            character, int(companion_base.get("security_stage") or 1)
        )
        companion_record = companion_base
    else:
        # Normalize raw robot dicts (from build_custom_robot or official archetypes) into combat shape.
        if robot_entry.get("workshop_kind") == "robot" and isinstance(
            robot_entry.get("combat_profile"), dict
        ):
            normalized = robot_entry
        else:
            raw_slug = str(robot_entry.get("slug") or robot_entry.get("id") or "").strip().lower()
            try:
                safe_slug = validate_workshop_slug(raw_slug)
            except ValueError:
                safe_slug = _generate_unique_slug(
                    str(robot_entry.get("name") or "robot"), fallback="robot"
                )
            normalized = build_combat_creature_from_robot(robot_entry, slug=safe_slug)

        slug = validate_workshop_slug(str(normalized["slug"]))
        source = (
            normalized.get("source_data")
            if isinstance(normalized.get("source_data"), dict)
            else {}
        )
        source_stats = source.get("stats") if isinstance(source.get("stats"), dict) else {}
        stats = normalized.get("stats") if isinstance(normalized.get("stats"), dict) else {}
        profile = (
            normalized.get("combat_profile")
            if isinstance(normalized.get("combat_profile"), dict)
            else {}
        )

        armor_class = _parse_int_prefix(
            profile.get("armor_class", stats.get("armor_class", source_stats.get("armor_class"))),
            default=3,
        )
        if normalized.get("max_hp") is not None:
            max_hp = max(1, int(normalized["max_hp"]))
        else:
            max_hp = max(
                1,
                _parse_int_prefix(
                    source_stats.get("hit_points", source.get("hit_points", stats.get("hit_dice"))),
                    default=50,
                ),
            )
        if normalized.get("current_hp") is not None:
            current_hp = int(normalized["current_hp"])
        else:
            current_hp = max_hp

        raw_status = str(normalized.get("status") or "active").strip().lower()
        if raw_status == "destroyed" or current_hp <= 0:
            raise ValueError("This robotic unit was destroyed and cannot be redeployed.")
        current_hp = max(1, min(max_hp, current_hp))

        hit_dice = max(
            1,
            _parse_int_prefix(
                profile.get("hit_dice", source_stats.get("hit_dice", source.get("hit_dice"))),
                default=max(1, max_hp // 5),
            ),
        )
        if normalized.get("energy_screen_max_hp") is not None:
            energy_screen_max_hp = max(0, int(normalized["energy_screen_max_hp"]))
        else:
            energy_screen_max_hp = max(
                0,
                int(
                    source_stats.get(
                        "energy_screen_hp",
                        source.get(
                            "energy_screen_hp",
                            normalized.get("energy_screen_hp", 0),
                        ),
                    )
                    or 0
                ),
            )
        if normalized.get("energy_screen_hp") is not None:
            energy_screen_hp = max(
                0, min(energy_screen_max_hp, int(normalized["energy_screen_hp"]))
            )
        else:
            energy_screen_hp = energy_screen_max_hp

        kills = max(0, int(normalized.get("kills") or 0))
        security_stage = int(normalized.get("security_stage") or 1)
        classification = str(
            source.get("classification")
            or source.get("category")
            or normalized.get("base_species")
            or "Robotic Unit"
        ).strip()

        raw_weapons = source.get("weapons")
        if isinstance(raw_weapons, list) and raw_weapons:
            weapons = [str(w).strip() for w in raw_weapons if str(w).strip()]
        else:
            weapons = [
                str(atk.get("name", "")).strip()
                for atk in (profile.get("attacks") or [])
                if isinstance(atk, dict) and str(atk.get("name", "")).strip()
            ]

        movement = str(stats.get("movement") or "12m/turn").strip()
        raw_power = source.get("power_source") or source.get("power_sources")
        if isinstance(raw_power, dict):
            power_source = str(raw_power.get("name") or "Broadcast power")
        else:
            power_source = str(raw_power or "Broadcast power, chemical battery")

        raw_sensors = source.get("sensors")
        if isinstance(raw_sensors, list):
            sensors = [
                str(s.get("name") if isinstance(s, dict) else s).strip()
                for s in raw_sensors
                if (isinstance(s, dict) and s.get("name")) or (isinstance(s, str) and s.strip())
            ]
        elif isinstance(raw_sensors, str) and raw_sensors.strip():
            sensors = [part.strip() for part in raw_sensors.split(",") if part.strip()]
        else:
            sensors = ["Standard (visual & audio)", "Infrared"]

        clearance = evaluate_robot_clearance(character, security_stage)

        companion_record = normalize_companion_robot(
            {
                "id": slug,
                "slug": slug,
                "name": str(normalized.get("name") or "Robotic Unit").strip(),
                "chassis_type": str(source.get("name") or classification).strip(),
                "classification": classification,
                "armor_class": armor_class,
                "hit_dice": hit_dice,
                "current_hp": current_hp,
                "max_hp": max_hp,
                "hit_points": current_hp,
                "energy_screen_hp": energy_screen_hp,
                "energy_screen_max_hp": energy_screen_max_hp,
                "security_stage": security_stage,
                "power_source": power_source,
                "sensors": sensors,
                "weapons": weapons,
                "movement": movement,
                "status": "active",
                "kills": kills,
                "image_url": str(normalized.get("image_url") or DEFAULT_ROBOT_IMAGE_URL),
                "clearance": clearance,
            }
        )

    # Permanent destruction rule: reject redeployment if this slug is already destroyed
    # on character.companions or in haven_state["released_companions"].
    slug_norm = slug.strip().lower()
    for entry in character.companions:
        if not isinstance(entry, dict):
            continue
        entry_slug = str(entry.get("slug") or entry.get("id") or "").strip().lower()
        if entry_slug == slug_norm and is_robot_destroyed(entry):
            raise ValueError("This robotic unit was destroyed and cannot be redeployed.")

    if isinstance(character.haven_state, dict):
        released_map = character.haven_state.get("released_companions")
        if isinstance(released_map, dict):
            for rel_key, rel_entry in released_map.items():
                if str(rel_key).strip().lower() == slug_norm and is_robot_destroyed(rel_entry):
                    raise ValueError("This robotic unit was destroyed and cannot be redeployed.")

    # Enforce 1-active-companion rule:
    # - Active companion with a DIFFERENT slug -> reject with ValueError.
    # - Active companion with the SAME slug -> update in place without free repair/kill erasure.
    # - Destroyed wreck (status == "destroyed" or current_hp <= 0) -> replace cleanly!
    existing_active = get_active_companion_robot(character)
    if existing_active is not None:
        active_slug = str(existing_active.get("slug") or existing_active.get("id") or "").strip().lower()
        if active_slug != slug_norm:
            raise ValueError(
                "Explorer already has an active companion robot. "
                "It must be destroyed in combat or released before assigning another."
            )
        if not entry_has_explicit_hp:
            preserved_hp = min(int(companion_record["max_hp"]), int(existing_active["current_hp"]))
            preserved_screen = min(
                int(companion_record["energy_screen_max_hp"]),
                int(existing_active["energy_screen_hp"]),
            )
            companion_record = normalize_companion_robot(
                {
                    **companion_record,
                    "current_hp": preserved_hp,
                    "hit_points": preserved_hp,
                    "energy_screen_hp": preserved_screen,
                    "kills": max(int(existing_active["kills"]), int(companion_record["kills"])),
                }
            )

    updated_companions: list[dict[str, Any]] = [companion_record]
    updated_character = character.model_copy(update={"companions": updated_companions})
    return companion_record, updated_character


def repair_companion_on_character(
    character: CharacterSheet,
    data: GameData,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Field-repair a surviving damaged companion robot using Domars."""
    del data  # Reserved for future repair item integrations.
    active = get_active_companion_robot(character)
    if active is None:
        latest = get_latest_companion_robot(character)
        if latest is not None and latest.get("status") == "destroyed":
            raise ValueError(
                "Destroyed companion robot cannot be field-repaired. "
                "Roll or assign a new companion robot."
            )
        raise ValueError("Explorer has no active companion robot to repair.")

    max_hp = int(active["max_hp"])
    cur_hp = int(active["current_hp"])
    screen_max = int(active["energy_screen_max_hp"])
    screen_cur = int(active["energy_screen_hp"])

    missing_hp = max(0, max_hp - cur_hp)
    missing_screen = max(0, screen_max - screen_cur)
    if missing_hp == 0 and missing_screen == 0:
        raise ValueError("Companion robot is already at full Chassis HP and Energy Screen capacity.")

    cost = max(5, missing_hp * 2 + missing_screen)
    if character.domars < cost:
        raise ValueError(
            f"Insufficient Domars for field repair (requires {cost} Domars, explorer has {character.domars})."
        )

    repaired = copy.deepcopy(active)
    repaired["current_hp"] = max_hp
    repaired["hit_points"] = max_hp
    repaired["energy_screen_hp"] = screen_max
    repaired["status"] = "active"

    target_slug = str(repaired["slug"])
    updated_companions: list[dict[str, Any]] = []
    replaced = False
    for entry in character.companions:
        if isinstance(entry, dict) and (
            entry.get("slug") == target_slug or entry.get("id") == target_slug
        ):
            updated_companions.append(repaired)
            replaced = True
        else:
            updated_companions.append(copy.deepcopy(entry))
    if not replaced:
        updated_companions = [repaired]

    updated_character = character.model_copy(
        update={
            "domars": character.domars - cost,
            "companions": updated_companions,
        }
    )
    result = {
        "repaired_hp": missing_hp,
        "repaired_screen": missing_screen,
        "cost_domars": cost,
        "new_domars": updated_character.domars,
        "companion": repaired,
    }
    return result, updated_character


def sync_companion_combat_state(
    character: CharacterSheet,
    companion_state: dict[str, Any] | None,
    *,
    destroyed_slugs: set[str] | None = None,
) -> CharacterSheet:
    """Persist surviving HP, Energy Screen, kills, or permanent destruction onto character.companions."""
    if not companion_state or not isinstance(companion_state, dict):
        return character
    if not character.companions:
        return character

    destroyed_norm = (
        {s.strip().lower() for s in destroyed_slugs if isinstance(s, str) and s.strip()}
        if destroyed_slugs
        else set()
    )
    target_slug = str(companion_state.get("slug") or companion_state.get("id") or "").strip().lower()
    updated_companions: list[dict[str, Any]] = []
    matched = False

    for entry in character.companions:
        if not isinstance(entry, dict):
            updated_companions.append(entry)
            continue
        entry_slug = str(entry.get("slug") or entry.get("id") or "").strip()
        entry_slug_norm = entry_slug.lower()
        is_match = (
            (bool(target_slug) and entry_slug_norm == target_slug)
            or (not target_slug and len(character.companions) == 1)
        )
        if not is_match:
            updated_companions.append(copy.deepcopy(entry))
            continue

        matched = True
        merged = normalize_companion_robot(entry)
        max_hp = int(merged["max_hp"])
        screen_max = int(merged["energy_screen_max_hp"])
        quarter_thresh = max(1, int(merged.get("quarter_hp_threshold") or max(1, max_hp // 4)))

        raw_status = str(companion_state.get("status") or merged["status"]).strip().lower()
        raw_hp = (
            int(companion_state["current_hp"])
            if companion_state.get("current_hp") is not None
            else int(merged["current_hp"])
        )
        kills = max(
            int(merged.get("kills") or 0),
            int(companion_state.get("kills") or 0),
        )
        merged["kills"] = kills

        already_destroyed = (
            merged["status"] == "destroyed"
            or int(merged["current_hp"]) <= 0
            or (bool(entry_slug_norm) and entry_slug_norm in destroyed_norm)
        )
        if already_destroyed or raw_status == "destroyed" or raw_hp <= 0:
            merged["status"] = "destroyed"
            merged["current_hp"] = 0
            merged["hit_points"] = 0
            merged["energy_screen_hp"] = 0
            merged["degradation_tier"] = min(3, max_hp // quarter_thresh)
            if already_destroyed and merged.get("destroyed_at") is not None:
                merged["destroyed_at"] = int(merged["destroyed_at"])
            else:
                merged["destroyed_at"] = int(
                    companion_state.get("destroyed_at") or merged.get("destroyed_at") or time.time()
                )
        else:
            clamped_hp = max(1, min(max_hp, raw_hp))
            raw_screen = (
                int(companion_state["energy_screen_hp"])
                if companion_state.get("energy_screen_hp") is not None
                else int(merged["energy_screen_hp"])
            )
            merged["status"] = "active"
            merged["current_hp"] = clamped_hp
            merged["hit_points"] = clamped_hp
            merged["energy_screen_hp"] = max(0, min(screen_max, raw_screen))
            merged["degradation_tier"] = min(3, max(0, max_hp - clamped_hp) // quarter_thresh)

        updated_companions.append(merged)

    if not matched:
        return character
    return character.model_copy(update={"companions": updated_companions})
