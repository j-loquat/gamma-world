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
from app.engine.workshop import (
    DEFAULT_ROBOT_IMAGE_URL,
    build_combat_creature_from_mutant,
    build_combat_creature_from_robot,
    evaluate_robot_clearance,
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


def assign_robot_to_character(
    character: CharacterSheet,
    robot_entry: dict[str, Any],
) -> tuple[dict[str, Any], CharacterSheet]:
    """Attach or update a robotic companion on an explorer's CharacterSheet."""
    if not isinstance(robot_entry, dict):
        raise ValueError("robot_entry must be a dictionary.")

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
            safe_slug = _generate_unique_slug(str(robot_entry.get("name") or "robot"), fallback="robot")
        normalized = build_combat_creature_from_robot(robot_entry, slug=safe_slug)

    slug = validate_workshop_slug(str(normalized["slug"]))
    source = normalized.get("source_data") if isinstance(normalized.get("source_data"), dict) else {}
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
    max_hp = max(
        1,
        _parse_int_prefix(
            source_stats.get("hit_points", source.get("hit_points", stats.get("hit_dice"))),
            default=50,
        ),
    )
    energy_screen_hp = max(
        0,
        int(
            normalized.get(
                "energy_screen_hp",
                source_stats.get("energy_screen_hp", source.get("energy_screen_hp", 0)),
            )
            or 0
        ),
    )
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
    clearance = evaluate_robot_clearance(character, security_stage)

    companion_record: dict[str, Any] = {
        "id": slug,
        "slug": slug,
        "name": str(normalized.get("name") or "Robotic Unit").strip(),
        "classification": classification,
        "armor_class": armor_class,
        "hit_points": max_hp,
        "max_hp": max_hp,
        "energy_screen_hp": energy_screen_hp,
        "security_stage": security_stage,
        "weapons": weapons,
        "movement": movement,
        "image_url": str(normalized.get("image_url") or DEFAULT_ROBOT_IMAGE_URL),
        "clearance": clearance,
    }

    updated_companions: list[dict[str, Any]] = []
    replaced = False
    for existing in character.companions:
        if isinstance(existing, dict) and existing.get("slug") == slug:
            updated_companions.append(companion_record)
            replaced = True
        else:
            updated_companions.append(copy.deepcopy(existing))
    if not replaced:
        updated_companions.append(companion_record)

    updated_character = character.model_copy(update={"companions": updated_companions})
    return companion_record, updated_character
