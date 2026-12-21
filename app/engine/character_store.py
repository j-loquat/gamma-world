"""Atomic JSON persistence and legacy character migration for Gamma World v2."""

from __future__ import annotations

import base64
import io
import json
import os
import re
import time
import uuid
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, Field, ValidationError
from slugify import slugify

from app.engine.characters import (
    Attributes,
    CharacterSheet,
    CharacterSummary,
    CharacterType,
    EquippedArmor,
    EquippedWeapon,
    InventoryItem,
    MutationCategory,
    compute_derived_modifiers,
    normalize_raw_mutation,
)
from app.engine.data_store import GameData
from app.engine.experience import get_experience_status
from app.engine.inventory_state import (
    ensure_equipment_uids,
    inventory_structure_signature,
)
from app.engine.solo_campaign import (
    extract_permanent_explorer_flags,
    get_active_campaign,
    has_active_campaign,
)

SAFE_CHAR_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,95}$")
MAX_PORTRAIT_BYTES = 8 * 1024 * 1024  # 8 MiB raw upload limit
MAX_PORTRAIT_DIMENSION = 1024
ALLOWED_PORTRAIT_FORMATS = frozenset({"PNG", "JPEG", "WEBP", "GIF"})
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class CharacterUpdateRequest(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    base_animal_species: str | None = Field(default=None, max_length=120)
    origin: str | None = Field(default=None, max_length=160)
    current_hp: int | None = Field(default=None, ge=-999, le=9999)
    max_hp: int | None = Field(default=None, ge=1, le=9999)
    armor_class: int | None = Field(default=None, ge=1, le=10)
    xp: int | None = Field(default=None, ge=0, le=10_000_000)
    xp_milestones_claimed: list[int] | None = None
    xp_to_hit_bonus: int | None = Field(default=None, ge=0, le=50)
    xp_non_energy_dmg_per_die: int | None = Field(default=None, ge=0, le=50)
    xp_bonus_history: list[dict[str, Any]] | None = None
    domars: int | None = Field(default=None, ge=0, le=10_000_000)
    gold: int | None = Field(default=None, ge=0, le=10_000_000)
    stage_id: int | None = Field(default=None, ge=0, le=100)
    inventory: list[InventoryItem] | None = None
    equipped_weapons: list[EquippedWeapon] | None = None
    equipped_armor: EquippedArmor | None = None
    equipped_shield: bool | None = None
    companions: list[dict[str, Any]] | None = None
    active_hazards: list[dict[str, Any]] | None = None
    campaign_journal: list[dict[str, Any]] | None = None
    expedition_state: dict[str, Any] | None = None
    faction_reputation: dict[str, int] | None = None
    discovered_lore: list[str] | None = None
    explorer_titles: list[str] | None = None
    completed_sectors: list[dict[str, Any]] | None = None
    campaign_stats: dict[str, int] | None = None
    haven_state: dict[str, Any] | None = None
    solo_campaign: dict[str, Any] | None = None
    explorer_flags: dict[str, Any] | None = None
    notes: str | None = Field(default=None, max_length=10000)
    backstory: str | None = Field(default=None, max_length=20000)
    portrait_url: str | None = None
    portrait_base64: str | None = None


def validate_char_id(char_id: str) -> str:
    """Validate character ID against strict allowlist regex to block path traversal."""
    if not char_id or not SAFE_CHAR_ID_RE.match(char_id):
        raise ValueError(f"Invalid character ID: {char_id!r}")
    return char_id


def _atomic_write_bytes(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_name = f".{target.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
    tmp_path = target.parent / tmp_name
    try:
        tmp_path.write_bytes(data)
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


def _atomic_write_json(target: Path, payload: dict[str, Any]) -> None:
    encoded = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
    _atomic_write_bytes(target, encoded)


def _validate_character_sheet(candidate: CharacterSheet) -> CharacterSheet:
    """Validate a candidate CharacterSheet before persisting to disk."""
    try:
        return CharacterSheet.model_validate(candidate.model_dump(mode="python"))
    except ValidationError as exc:
        details = "; ".join(
            f"{'.'.join(str(part) for part in err.get('loc', ())) or 'field'}: "
            f"{err.get('msg', 'invalid value')}"
            for err in exc.errors()
        )
        raise ValueError(f"Character validation failed: {details}") from exc


def _compute_next_inventory_revision(
    existing: CharacterSheet | None,
    normalized: CharacterSheet,
) -> int:
    """Compute the persisted inventory_revision, auto-bumping on structural changes."""
    incoming_rev = max(0, int(normalized.inventory_revision))
    if existing is None:
        return max(1, incoming_rev)
    existing_rev = max(0, int(existing.inventory_revision))
    if inventory_structure_signature(existing.inventory) != inventory_structure_signature(
        normalized.inventory
    ):
        return max(existing_rev + 1, incoming_rev)
    return max(existing_rev, incoming_rev)


def _decode_portrait_base64(raw_b64: str) -> bytes:
    """Decode and validate a PNG/JPEG/WebP/GIF portrait data URL and normalize to PNG bytes."""
    cleaned = raw_b64.strip()
    if "," in cleaned and cleaned.lower().startswith("data:"):
        cleaned = cleaned.split(",", 1)[1].strip()
    try:
        raw_bytes = base64.b64decode(cleaned, validate=True)
    except Exception as exc:
        raise ValueError("Invalid base64 portrait payload.") from exc
    if not raw_bytes:
        raise ValueError("Portrait image payload is empty.")
    if len(raw_bytes) > MAX_PORTRAIT_BYTES:
        raise ValueError("Portrait image exceeds maximum size of 8 MB.")

    try:
        with Image.open(io.BytesIO(raw_bytes)) as probe:
            img_format = (probe.format or "").upper()
            if img_format not in ALLOWED_PORTRAIT_FORMATS:
                raise ValueError("Portrait image must be a valid PNG, JPEG, WebP, or GIF file.")
            probe.verify()

        with Image.open(io.BytesIO(raw_bytes)) as img:
            normalized = ImageOps.exif_transpose(img)
            if normalized.mode in ("RGBA", "LA") or (
                normalized.mode == "P" and "transparency" in normalized.info
            ):
                normalized = normalized.convert("RGBA")
            else:
                normalized = normalized.convert("RGB")
            if (
                normalized.width > MAX_PORTRAIT_DIMENSION
                or normalized.height > MAX_PORTRAIT_DIMENSION
            ):
                normalized.thumbnail(
                    (MAX_PORTRAIT_DIMENSION, MAX_PORTRAIT_DIMENSION),
                    Image.Resampling.LANCZOS,
                )
            out = io.BytesIO()
            normalized.save(out, format="PNG", optimize=True)
            return out.getvalue()
    except ValueError:
        raise
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("Portrait image must be a valid PNG, JPEG, WebP, or GIF file.") from exc


def _decode_png_base64(raw_b64: str) -> bytes:
    """Backward-compatible alias for portrait base64 validation and PNG normalization."""
    return _decode_portrait_base64(raw_b64)


def _generate_char_id(name: str) -> str:
    base_slug = slugify(name or "mutant")[:48] or "mutant"
    ts = int(time.time())
    short_uid = uuid.uuid4().hex[:6]
    candidate = f"{base_slug}-{ts}-{short_uid}"
    return validate_char_id(candidate)


class CharacterStore:
    """Persistent store for v2 character sheets with non-destructive legacy migration."""

    def __init__(
        self,
        characters_dir: Path,
        legacy_characters_dir: Path | None,
        game_data: GameData,
        images_dir: Path | None = None,
    ) -> None:
        self.characters_dir = characters_dir
        self.portraits_dir = characters_dir / "portraits"
        self.legacy_characters_dir = legacy_characters_dir
        self.game_data = game_data
        self.images_dir = images_dir
        self._migration_marker = self.characters_dir / ".legacy_migrated"
        self.ensure_migrated()

    def _safe_char_path(self, char_id: str) -> Path:
        safe_id = validate_char_id(char_id)
        resolved_base = self.characters_dir.resolve()
        candidate = (resolved_base / f"{safe_id}.json").resolve()
        try:
            candidate.relative_to(resolved_base)
        except ValueError as exc:
            raise ValueError("Character path escapes characters directory.") from exc
        return candidate

    def _safe_portrait_path(self, char_id: str) -> Path:
        safe_id = validate_char_id(char_id)
        resolved_base = self.portraits_dir.resolve()
        candidate = (resolved_base / f"{safe_id}.png").resolve()
        try:
            candidate.relative_to(resolved_base)
        except ValueError as exc:
            raise ValueError("Portrait path escapes portraits directory.") from exc
        return candidate

    def ensure_migrated(self) -> int:
        """Non-destructively migrate legacy ../characters/*.json on first load."""
        self.characters_dir.mkdir(parents=True, exist_ok=True)
        self.portraits_dir.mkdir(parents=True, exist_ok=True)

        if self._migration_marker.exists():
            return 0
        if any(self.characters_dir.glob("*.json")):
            self._migration_marker.write_text("existing\n", encoding="utf-8")
            return 0
        if self.legacy_characters_dir is None or not self.legacy_characters_dir.is_dir():
            return 0

        # Read legacy index.json for saved timestamps and portrait hints if present
        index_meta: dict[str, dict[str, Any]] = {}
        legacy_index = self.legacy_characters_dir / "index.json"
        if legacy_index.is_file():
            try:
                raw_index = json.loads(legacy_index.read_text(encoding="utf-8"))
                if isinstance(raw_index, list):
                    for entry in raw_index:
                        if isinstance(entry, dict) and entry.get("id"):
                            index_meta[str(entry["id"])] = entry
            except Exception:
                index_meta = {}

        migrated = 0
        for legacy_file in sorted(self.legacy_characters_dir.glob("*.json")):
            if legacy_file.name.lower() == "index.json":
                continue
            char_id = legacy_file.stem.lower()
            if not SAFE_CHAR_ID_RE.match(char_id):
                continue
            try:
                raw = json.loads(legacy_file.read_text(encoding="utf-8"))
                sheet = self._convert_legacy_character(char_id, raw, index_meta.get(char_id, {}))
                _atomic_write_json(self._safe_char_path(char_id), sheet.model_dump(mode="json"))
                migrated += 1
            except Exception:
                continue

        self._migration_marker.write_text(f"migrated={migrated}\n", encoding="utf-8")
        return migrated

    def _convert_legacy_character(
        self,
        char_id: str,
        raw: dict[str, Any],
        meta: dict[str, Any],
    ) -> CharacterSheet:
        raw_type = str(raw.get("character_type", CharacterType.HUMANOID.value))
        char_type = CharacterType(raw_type)
        raw_attrs = raw.get("attributes") or {}
        attrs = Attributes(
            mental_strength=int(raw_attrs.get("mental_strength", 10)),
            intelligence=int(raw_attrs.get("intelligence", 10)),
            dexterity=int(raw_attrs.get("dexterity", 10)),
            charisma=int(raw_attrs.get("charisma", 10)),
            constitution=int(raw_attrs.get("constitution", 10)),
            physical_strength=int(raw_attrs.get("physical_strength", 10)),
        )
        modifiers = compute_derived_modifiers(attrs, char_type, self.game_data.attributes)
        max_hp = max(1, int(raw.get("hit_points", raw.get("max_hp", 10))))

        phys = [
            normalize_raw_mutation(m, MutationCategory.PHYSICAL)
            for m in (raw.get("physical_mutations") or [])
            if isinstance(m, dict)
        ]
        ment = [
            normalize_raw_mutation(m, MutationCategory.MENTAL)
            for m in (raw.get("mental_mutations") or [])
            if isinstance(m, dict)
        ]

        portrait_url: str | None = None
        if raw.get("portrait_url"):
            portrait_url = str(raw["portrait_url"])
        elif meta.get("image"):
            image_name = Path(str(meta["image"])).name
            if self.images_dir and (self.images_dir / "characters" / image_name).is_file():
                portrait_url = f"/assets/images/characters/{image_name}"
            else:
                portrait_url = f"/assets/images/{image_name}"
        elif self.images_dir and (self.images_dir / "characters" / f"{char_id}.png").is_file():
            portrait_url = f"/assets/images/characters/{char_id}.png"
        elif self.images_dir and (self.images_dir / f"{char_id}.png").is_file():
            portrait_url = f"/assets/images/{char_id}.png"

        saved_ts = meta.get("saved")
        created_at = int(saved_ts) if isinstance(saved_ts, (int, float)) else int(time.time())

        return CharacterSheet(
            id=char_id,
            name=str(raw.get("name") or meta.get("name") or char_id),
            character_type=char_type,
            base_animal_species=raw.get("base_animal_species"),
            attributes=attrs,
            modifiers=modifiers,
            max_hp=max_hp,
            current_hp=max_hp,
            armor_class=10,
            xp=0,
            domars=0,
            gold=0,
            stage_id=None,
            physical_mutations=phys,
            mental_mutations=ment,
            inventory=[],
            notes="",
            backstory=str(raw.get("backstory") or raw.get("description") or ""),
            portrait_url=portrait_url,
            generation_log=[str(line) for line in (raw.get("generation_log") or [])],
            created_at=created_at,
            updated_at=created_at,
        )

    def _to_summary(self, sheet: CharacterSheet) -> CharacterSummary:
        exp_state = sheet.expedition_state if isinstance(sheet.expedition_state, dict) else None
        active_comp = next(
            (
                c
                for c in (sheet.companions or [])
                if isinstance(c, dict)
                and str(c.get("status") or "active").strip().lower() != "destroyed"
                and int(c.get("current_hp", c.get("hp", 1)) or 0) > 0
            ),
            None,
        )
        exp_status = get_experience_status(sheet)
        unid_count = sum(
            max(0, int(item.quantity))
            for item in (sheet.inventory or [])
            if (
                item.name.strip().lower().startswith("unidentified ancient relic")
                or ("unidentified" in item.name.lower() and "relic" in item.name.lower())
            )
        )
        stats = sheet.campaign_stats if isinstance(sheet.campaign_stats, dict) else {}
        expeditions_done = max(
            int(stats.get("expeditions_completed", 0) or 0),
            len(sheet.completed_sectors or []),
        )
        raw_bio = " ".join(str(sheet.backstory or "").split())
        if len(raw_bio) > 140:
            preview = raw_bio[:140].rsplit(" ", 1)[0].rstrip(",.;:-") + "..."
        else:
            preview = raw_bio
        campaign_active = has_active_campaign(sheet)
        campaign = get_active_campaign(sheet) if campaign_active else None
        campaign_title = str(campaign.get("title") or "") if campaign else ""
        campaign_act = int((campaign.get("spine") or {}).get("act") or 1) if campaign else 0

        return CharacterSummary(
            id=sheet.id or "",
            name=sheet.name or "Unnamed",
            character_type=sheet.character_type,
            base_animal_species=sheet.base_animal_species,
            origin=sheet.origin or "",
            max_hp=sheet.max_hp,
            current_hp=sheet.current_hp,
            armor_class=sheet.armor_class,
            xp=sheet.xp,
            domars=sheet.domars,
            portrait_url=sheet.portrait_url,
            mutation_count=len(sheet.physical_mutations) + len(sheet.mental_mutations),
            has_expedition=exp_state is not None,
            active_sector=str(exp_state.get("sector_name") or "") if exp_state else "",
            has_active_campaign=campaign_active,
            campaign_title=campaign_title,
            campaign_act=campaign_act,
            companion_name=str(active_comp.get("name") or "") if active_comp else "",
            companion_tier=str(active_comp.get("tier") or "") if active_comp else "",
            explorer_titles=list(sheet.explorer_titles or []),
            pending_milestones=int(exp_status.get("pending_count", 0)),
            unidentified_relic_count=unid_count,
            active_hazard_count=len(sheet.active_hazards or []),
            expeditions_completed=expeditions_done,
            backstory_preview=preview,
            created_at=sheet.created_at,
            updated_at=sheet.updated_at,
        )

    def list_characters(
        self,
        query: str | None = None,
        character_type: str | None = None,
    ) -> list[CharacterSummary]:
        self.ensure_migrated()
        summaries: list[CharacterSummary] = []
        q_norm = (query or "").strip().lower()
        type_norm = (character_type or "").strip().lower()

        for path in sorted(self.characters_dir.glob("*.json")):
            if not SAFE_CHAR_ID_RE.match(path.stem):
                continue
            try:
                sheet = CharacterSheet.model_validate_json(path.read_text(encoding="utf-8"))
            except Exception:
                continue

            if type_norm and sheet.character_type.value.lower() != type_norm:
                continue

            if q_norm:
                haystack = " ".join(
                    [
                        sheet.name,
                        sheet.character_type.value,
                        sheet.base_animal_species or "",
                        sheet.backstory,
                        sheet.notes,
                        *(m.name for m in sheet.physical_mutations),
                        *(m.name for m in sheet.mental_mutations),
                    ]
                ).lower()
                if q_norm not in haystack:
                    continue

            summaries.append(self._to_summary(sheet))

        summaries.sort(key=lambda s: (s.updated_at or s.created_at or 0, s.name.lower()), reverse=True)
        return summaries

    def _read_existing_sheet(self, path: Path) -> CharacterSheet | None:
        if not path.is_file():
            return None
        try:
            return CharacterSheet.model_validate_json(path.read_text(encoding="utf-8"))
        except Exception:
            return None

    def get_character(self, char_id: str) -> CharacterSheet | None:
        self.ensure_migrated()
        path = self._safe_char_path(char_id)
        if not path.is_file():
            return None
        sheet = CharacterSheet.model_validate_json(path.read_text(encoding="utf-8"))
        # Always keep derived modifiers fresh
        recomputed = compute_derived_modifiers(
            sheet.attributes, sheet.character_type, self.game_data.attributes
        )
        merged_flags = extract_permanent_explorer_flags(sheet)
        loaded = sheet.model_copy(
            update={
                "id": char_id,
                "modifiers": recomputed,
                "explorer_flags": merged_flags,
            }
        )
        return ensure_equipment_uids(loaded, char_id=char_id, deterministic=True)

    def save_character(
        self,
        sheet: CharacterSheet,
        portrait_base64: str | None = None,
    ) -> CharacterSheet:
        self.ensure_migrated()
        char_id = validate_char_id(sheet.id) if sheet.id else _generate_char_id(sheet.name)
        char_path = self._safe_char_path(char_id)
        existing = self._read_existing_sheet(char_path)
        now = int(time.time())
        portrait_url = f"/assets/portraits/{char_id}.png" if portrait_base64 else sheet.portrait_url

        modifiers = compute_derived_modifiers(
            sheet.attributes, sheet.character_type, self.game_data.attributes
        )
        normalized = ensure_equipment_uids(sheet, char_id=char_id, deterministic=False)
        next_revision = _compute_next_inventory_revision(existing, normalized)
        merged_flags = extract_permanent_explorer_flags(normalized)
        enforced_rep = (
            normalized.faction_reputation
            if has_active_campaign(normalized)
            else {}
        )
        candidate = normalized.model_copy(
            update={
                "id": char_id,
                "name": normalized.name.strip() or "Unnamed Mutant",
                "modifiers": modifiers,
                "explorer_flags": merged_flags,
                "faction_reputation": enforced_rep,
                "inventory_revision": next_revision,
                "portrait_url": portrait_url,
                "created_at": normalized.created_at or now,
                "updated_at": now,
            }
        )
        saved = _validate_character_sheet(candidate)

        if portrait_base64:
            png_bytes = _decode_png_base64(portrait_base64)
            portrait_path = self._safe_portrait_path(char_id)
            _atomic_write_bytes(portrait_path, png_bytes)

        _atomic_write_json(char_path, saved.model_dump(mode="json"))
        return saved

    def update_character(
        self,
        char_id: str,
        patch: CharacterUpdateRequest,
    ) -> CharacterSheet | None:
        existing = self.get_character(char_id)
        if existing is None:
            return None
        char_path = self._safe_char_path(char_id)
        raw_existing = self._read_existing_sheet(char_path)

        _non_nullable_fields = {
            "name",
            "origin",
            "current_hp",
            "max_hp",
            "armor_class",
            "xp",
            "xp_milestones_claimed",
            "xp_to_hit_bonus",
            "xp_non_energy_dmg_per_die",
            "xp_bonus_history",
            "domars",
            "gold",
            "inventory",
            "inventory_revision",
            "equipped_weapons",
            "equipped_shield",
            "companions",
            "active_hazards",
            "campaign_journal",
            "faction_reputation",
            "discovered_lore",
            "explorer_titles",
            "completed_sectors",
            "campaign_stats",
            "haven_state",
            "explorer_flags",
            "notes",
            "backstory",
        }
        updates: dict[str, Any] = {}
        for field in patch.model_fields_set:
            if field == "portrait_base64":
                continue
            value = getattr(patch, field)
            if field in _non_nullable_fields and value is None:
                continue
            updates[field] = value
        portrait_url = (
            f"/assets/portraits/{char_id}.png"
            if patch.portrait_base64
            else updates.get("portrait_url", existing.portrait_url)
        )

        updates["portrait_url"] = portrait_url
        updates["updated_at"] = int(time.time())
        candidate = existing.model_copy(update=updates)
        normalized = ensure_equipment_uids(candidate, char_id=char_id, deterministic=False)
        next_revision = _compute_next_inventory_revision(
            raw_existing if raw_existing is not None else existing,
            normalized,
        )
        merged_flags = extract_permanent_explorer_flags(normalized)
        enforced_rep = (
            normalized.faction_reputation
            if has_active_campaign(normalized)
            else {}
        )
        normalized = normalized.model_copy(
            update={
                "inventory_revision": next_revision,
                "explorer_flags": merged_flags,
                "faction_reputation": enforced_rep,
            }
        )
        updated = _validate_character_sheet(normalized)

        if patch.portrait_base64:
            png_bytes = _decode_png_base64(patch.portrait_base64)
            portrait_path = self._safe_portrait_path(char_id)
            _atomic_write_bytes(portrait_path, png_bytes)

        _atomic_write_json(char_path, updated.model_dump(mode="json"))
        return updated

    def delete_character(self, char_id: str) -> bool:
        self.ensure_migrated()
        path = self._safe_char_path(char_id)
        if not path.is_file():
            return False
        path.unlink()
        portrait_path = self._safe_portrait_path(char_id)
        if portrait_path.is_file():
            try:
                portrait_path.unlink()
            except OSError:
                pass
        return True
