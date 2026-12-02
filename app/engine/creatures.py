"""Bestiary query and encounter-rolling logic for Gamma World 1e."""

from __future__ import annotations

import copy
import random
import re
from typing import Any

from app.engine.data_store import GameData
from app.engine.dice import parse_and_roll, roll_individual

_FIXED_HP_RE = re.compile(r"^\s*(\d+)\s*(?:hit\s*points?|hp)\b", re.IGNORECASE)
_LEADING_INT_RE = re.compile(r"^\s*(\d+)")
_WILD_RANGE_RE = re.compile(r"\((\d+\s*[-–]\s*\d+)[^)]*\)")


def _format_creature(creature: dict[str, Any]) -> dict[str, Any]:
    slug = creature["slug"]
    formatted: dict[str, Any] = {
        "slug": slug,
        "name": creature["name"],
        "base_species": creature["base_species"],
        "image_url": f"/assets/images/creatures/{slug}.png",
        "stats": dict(creature["stats"]),
        "special_abilities": [dict(a) for a in creature.get("special_abilities", [])],
        "description": creature.get("description", ""),
    }
    if isinstance(creature.get("combat_profile"), dict):
        formatted["combat_profile"] = copy.deepcopy(creature["combat_profile"])
    return formatted


def list_species(data: GameData) -> list[str]:
    """Return sorted unique base_species names."""
    return sorted({c["base_species"] for c in data.creatures})


def list_creatures(
    data: GameData,
    query: str | None = None,
    species: str | None = None,
) -> list[dict[str, Any]]:
    """Filter creatures by optional text query and/or base_species."""
    q = query.strip().lower() if query else ""
    sp = species.strip().lower() if species else ""

    results: list[dict[str, Any]] = []
    for creature in data.creatures:
        if sp and creature["base_species"].lower() != sp:
            continue
        if q:
            haystack_parts = [
                creature["name"],
                creature["base_species"],
                creature.get("description", ""),
            ]
            for ability in creature.get("special_abilities", []):
                haystack_parts.append(ability.get("name", ""))
                haystack_parts.append(ability.get("description", ""))
            haystack = " ".join(haystack_parts).lower()
            if q not in haystack:
                continue
        results.append(_format_creature(creature))
    return results


def get_creature(data: GameData, slug: str) -> dict[str, Any] | None:
    """Return a single creature by slug, or None if not found."""
    creature = data.creatures_by_slug.get(slug)
    if creature is None:
        return None
    return _format_creature(creature)


def roll_creature_hp(
    hit_dice_expr: str,
    rng: random.Random | None = None,
) -> tuple[int, list[int], bool]:
    """Roll Hit Points for a single creature from its ``hit_dice`` stat.

    Returns ``(hp_total, die_rolls, is_fixed_hp)``.
    Android subtypes specify fixed Hit Points (e.g. ``"50 Hit Points"``).
    Standard creatures roll ``N`` six-sided dice (``Nd6``).
    """
    raw = str(hit_dice_expr).strip()
    fixed_match = _FIXED_HP_RE.match(raw)
    if fixed_match:
        hp = int(fixed_match.group(1))
        return hp, [hp], True

    hd_match = _LEADING_INT_RE.match(raw)
    if not hd_match:
        raise ValueError(f"Cannot parse hit dice expression: {hit_dice_expr!r}")

    hit_dice = int(hd_match.group(1))
    rolls = roll_individual(hit_dice, 6, rng=rng)
    return sum(rolls), rolls, False


def roll_creature_encounter(
    creature: dict[str, Any],
    rng: random.Random | None = None,
    wild: bool = False,
) -> dict[str, Any]:
    """Roll an encounter for ``creature``: number appearing and individual HP."""
    generator = rng if rng is not None else random.Random()
    stats = creature["stats"]
    num_expr = str(stats["number_appearing"])
    hd_expr = str(stats["hit_dice"])

    wild_match = _WILD_RANGE_RE.search(num_expr)
    has_wild_variant = wild_match is not None

    if wild and wild_match:
        count_roll = parse_and_roll(wild_match.group(1), rng=generator)
    else:
        count_roll = parse_and_roll(num_expr, rng=generator)

    count = max(1, count_roll.total)
    individuals: list[dict[str, Any]] = []
    is_fixed_hp = False

    for idx in range(1, count + 1):
        hp, rolls, fixed = roll_creature_hp(hd_expr, rng=generator)
        is_fixed_hp = fixed
        individuals.append(
            {
                "index": idx,
                "hp": hp,
                "rolls": rolls,
            }
        )

    return {
        "slug": creature["slug"],
        "name": creature["name"],
        "number_appearing_expr": num_expr,
        "hit_dice_expr": hd_expr,
        "wild": bool(wild and has_wild_variant),
        "has_wild_variant": has_wild_variant,
        "count": count,
        "is_fixed_hp": is_fixed_hp,
        "individuals": individuals,
        "total_hp": sum(ind["hp"] for ind in individuals),
    }
