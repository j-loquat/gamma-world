"""Atomic JSON persistence for Gamma World tabletop Referee session prep packets."""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field
from slugify import slugify

SAFE_PACKET_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
MAX_PACKET_SLUG_LEN = 64


class PacketConflictError(ValueError):
    """Raised when a session prep packet save fails an optimistic revision check."""


class SessionPrepPacket(BaseModel):
    """Full saved tabletop Referee session prep packet."""

    slug: str = Field(default="", max_length=MAX_PACKET_SLUG_LEN)
    title: str = Field(..., min_length=1, max_length=160)
    campaign_name: str = Field(default="", max_length=160)
    session_number: int = Field(default=1, ge=1, le=9999)
    packet_revision: int = Field(default=0, ge=0)
    sector_notes: str = Field(default="", max_length=20000)
    locations: list[dict[str, Any]] = Field(default_factory=list)
    encounters: list[dict[str, Any]] = Field(default_factory=list)
    npcs: list[dict[str, Any]] = Field(default_factory=list)
    hoards: list[dict[str, Any]] = Field(default_factory=list)
    handouts: list[dict[str, Any]] = Field(default_factory=list)
    referee_notes: str = Field(default="", max_length=20000)
    created_at: int | None = None
    updated_at: int | None = None


class SessionPrepSummary(BaseModel):
    """Lightweight summary metadata for listing saved session prep packets."""

    slug: str
    title: str
    campaign_name: str = ""
    session_number: int = 1
    packet_revision: int = Field(default=0, ge=0)
    location_count: int = 0
    encounter_count: int = 0
    npc_count: int = 0
    hoard_count: int = 0
    handout_count: int = 0
    created_at: int | None = None
    updated_at: int | None = None


def validate_packet_slug(slug: str) -> str:
    """Validate a campaign packet slug against the strict allowlist regex."""
    if (
        not isinstance(slug, str)
        or not slug
        or len(slug) > MAX_PACKET_SLUG_LEN
        or not SAFE_PACKET_SLUG_RE.match(slug)
    ):
        raise ValueError(f"Invalid campaign packet slug: {slug!r}")
    return slug


def safe_resolve_under(base_dir: Path, relative_name: str) -> Path:
    """Resolve ``relative_name`` strictly within ``base_dir``, blocking path traversal."""
    if (
        not relative_name
        or "/" in relative_name
        or "\\" in relative_name
        or ".." in relative_name
    ):
        raise ValueError(f"Invalid relative filename: {relative_name!r}")
    resolved_base = base_dir.resolve()
    candidate = (resolved_base / relative_name).resolve()
    try:
        candidate.relative_to(resolved_base)
    except ValueError as exc:
        raise ValueError("Packet path escapes campaigns directory.") from exc
    return candidate


def _atomic_write_json(target: Path, payload: dict[str, Any]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_name = f".{target.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
    tmp_path = target.parent / tmp_name
    encoded = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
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


def _generate_packet_slug(title: str, fallback: str = "session") -> str:
    base = slugify(title or fallback)[:54].strip("-") or fallback
    short_hex = uuid.uuid4().hex[:6]
    candidate = f"{base}-{short_hex}"
    if len(candidate) > MAX_PACKET_SLUG_LEN:
        trim_len = MAX_PACKET_SLUG_LEN - len(short_hex) - 1
        trimmed_base = base[:trim_len].rstrip("-") or fallback
        candidate = f"{trimmed_base}-{short_hex}"
    return validate_packet_slug(candidate)


def _to_summary(packet: SessionPrepPacket) -> SessionPrepSummary:
    return SessionPrepSummary(
        slug=packet.slug,
        title=packet.title,
        campaign_name=packet.campaign_name,
        session_number=packet.session_number,
        packet_revision=packet.packet_revision,
        location_count=len(packet.locations),
        encounter_count=len(packet.encounters),
        npc_count=len(packet.npcs),
        hoard_count=len(packet.hoards),
        handout_count=len(packet.handouts),
        created_at=packet.created_at,
        updated_at=packet.updated_at,
    )


class CampaignStore:
    """Atomic JSON file store for tabletop Referee campaign session prep packets."""

    def __init__(self, campaigns_dir: Path) -> None:
        self.campaigns_dir = campaigns_dir

    def _safe_packet_path(self, slug: str) -> Path:
        safe_slug = validate_packet_slug(slug)
        return safe_resolve_under(self.campaigns_dir, f"{safe_slug}.json")

    def list_packets(self) -> list[SessionPrepSummary]:
        """Return all saved session prep packet summaries sorted newest-first."""
        if not self.campaigns_dir.is_dir():
            return []

        summaries: list[SessionPrepSummary] = []
        for path in sorted(self.campaigns_dir.glob("*.json")):
            stem = path.stem
            if len(stem) > MAX_PACKET_SLUG_LEN or not SAFE_PACKET_SLUG_RE.match(stem):
                continue
            try:
                packet = SessionPrepPacket.model_validate_json(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            packet = packet.model_copy(update={"slug": stem})
            summaries.append(_to_summary(packet))

        summaries.sort(
            key=lambda s: (s.updated_at or s.created_at or 0, s.title.lower()),
            reverse=True,
        )
        return summaries

    def get_packet(self, slug: str) -> SessionPrepPacket | None:
        """Load a single session prep packet by slug, or return None if absent."""
        path = self._safe_packet_path(slug)
        if not path.is_file():
            return None
        packet = SessionPrepPacket.model_validate_json(path.read_text(encoding="utf-8"))
        return packet.model_copy(update={"slug": slug})

    def save_packet(
        self,
        packet: SessionPrepPacket | dict[str, Any],
        *,
        expected_revision: int | None = None,
    ) -> SessionPrepPacket:
        """Validate and atomically persist a session prep packet to ``campaigns/``."""
        model = (
            packet
            if isinstance(packet, SessionPrepPacket)
            else SessionPrepPacket.model_validate(packet)
        )
        raw_slug = (model.slug or "").strip()
        slug = validate_packet_slug(raw_slug) if raw_slug else _generate_packet_slug(model.title)

        target_path = self._safe_packet_path(slug)
        existing: SessionPrepPacket | None = None
        if target_path.is_file():
            try:
                existing = SessionPrepPacket.model_validate_json(
                    target_path.read_text(encoding="utf-8")
                )
            except Exception:
                existing = None

        if expected_revision is not None:
            current_rev = existing.packet_revision if existing is not None else 0
            if expected_revision != current_rev:
                raise PacketConflictError(
                    f"Session packet '{slug}' was modified in another view "
                    f"(expected revision {expected_revision}, current revision {current_rev}). "
                    "Reload and try again."
                )

        next_revision = (
            existing.packet_revision + 1
            if existing is not None
            else max(1, model.packet_revision)
        )
        existing_created_at = existing.created_at if existing is not None else None

        now = int(time.time())
        saved = model.model_copy(
            update={
                "slug": slug,
                "title": model.title.strip() or "Untitled Session Packet",
                "campaign_name": model.campaign_name.strip(),
                "packet_revision": next_revision,
                "created_at": model.created_at or existing_created_at or now,
                "updated_at": now,
            }
        )
        validated = SessionPrepPacket.model_validate(saved.model_dump(mode="python"))
        _atomic_write_json(target_path, validated.model_dump(mode="json"))
        return validated

    def delete_packet(self, slug: str) -> bool:
        """Delete a saved session prep packet by slug. Returns True if removed."""
        path = self._safe_packet_path(slug)
        if not path.is_file():
            return False
        path.unlink()
        return True
