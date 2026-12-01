"""Immutable startup data store for Gamma World v2."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any

from slugify import slugify

OPTIONAL_DATASETS: tuple[tuple[str, str], ...] = (
    ("artifacts", "artifacts.json"),
    ("artifact_charts", "artifact_charts.json"),
    ("matrices", "matrices.json"),
    ("alliances", "alliances.json"),
    ("encounters", "encounters.json"),
    ("robots", "robots.json"),
)


@dataclass(frozen=True)
class GameData:
    """Immutable container for all static Gamma World rules data."""

    creatures: tuple[dict[str, Any], ...]
    creatures_by_slug: Mapping[str, dict[str, Any]]
    attributes: dict[str, Any]
    physical_mutations: tuple[dict[str, Any], ...]
    mental_mutations: tuple[dict[str, Any], ...]
    plant_mutations: tuple[dict[str, Any], ...]
    backstory: str
    artifacts: Any | None = None
    artifact_charts: Any | None = None
    matrices: Any | None = None
    alliances: Any | None = None
    encounters: Any | None = None
    robots: Any | None = None
    loaded_datasets: tuple[str, ...] = ()


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _normalize_creature(raw: dict[str, Any]) -> dict[str, Any]:
    creature = dict(raw)
    slug = creature.get("slug") or slugify(str(creature["name"]))
    creature["slug"] = slug
    creature["image"] = f"/assets/images/creatures/{slug}.png"
    creature["image_url"] = f"/assets/images/creatures/{slug}.png"
    return creature


def load_game_data(data_dir: Path) -> GameData:
    """Load all Phase 1 datasets and any optional Phase 3-5 JSON files present."""
    loaded: list[str] = []

    raw_creatures = _read_json(data_dir / "creatures.json")
    creatures = tuple(_normalize_creature(c) for c in raw_creatures)
    creatures_by_slug = MappingProxyType({c["slug"]: c for c in creatures})
    loaded.append("creatures")

    attributes = _read_json(data_dir / "attributes.json")
    loaded.append("attributes")

    phys_raw = _read_json(data_dir / "physical_mutations.json")
    physical_mutations = tuple(
        phys_raw["physicalMutations"] if isinstance(phys_raw, dict) else phys_raw
    )
    loaded.append("physical_mutations")

    mental_raw = _read_json(data_dir / "mental_mutations.json")
    mental_mutations = tuple(
        mental_raw["mentalMutations"] if isinstance(mental_raw, dict) else mental_raw
    )
    loaded.append("mental_mutations")

    plant_raw = _read_json(data_dir / "plant_mutations.json")
    plant_mutations = tuple(
        plant_raw["plantVegetableMutations"] if isinstance(plant_raw, dict) else plant_raw
    )
    loaded.append("plant_mutations")

    backstory = (data_dir / "backstory.md").read_text(encoding="utf-8")
    loaded.append("backstory")

    optional_values: dict[str, Any] = {}
    for field_name, filename in OPTIONAL_DATASETS:
        file_path = data_dir / filename
        if file_path.is_file():
            optional_values[field_name] = _read_json(file_path)
            loaded.append(field_name)
        else:
            optional_values[field_name] = None

    return GameData(
        creatures=creatures,
        creatures_by_slug=creatures_by_slug,
        attributes=attributes,
        physical_mutations=physical_mutations,
        mental_mutations=mental_mutations,
        plant_mutations=plant_mutations,
        backstory=backstory,
        artifacts=optional_values["artifacts"],
        artifact_charts=optional_values["artifact_charts"],
        matrices=optional_values["matrices"],
        alliances=optional_values["alliances"],
        encounters=optional_values["encounters"],
        robots=optional_values["robots"],
        loaded_datasets=tuple(loaded),
    )
