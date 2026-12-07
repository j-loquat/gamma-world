"""Official 1978 Gamma World 1st Edition Experience System (Rulebook pp. 41-42).

Pure Python rules module (no FastAPI imports) implementing:
- Canonical 1978 XP milestones (3,000 through 1,000,000, then every +1,000,000).
- Complete 1978 page 42 Artifact & Robot Identification XP tables (all 80 catalog artifacts + 16 robots).
- 1d10 Experience Bonus Matrix with 18-point attribute ceiling (no bonus / no reroll when already >= 18)
  and permanent physical to-hit / non-energy weapon damage-per-die progression.
"""

from __future__ import annotations

import random
import re
from typing import Any

from app.engine.characters import CharacterSheet, compute_derived_modifiers
from app.engine.data_store import GameData
from app.engine.dice import roll_dice

BASE_XP_MILESTONES: tuple[int, ...] = (
    3000,
    6000,
    12000,
    25000,
    50000,
    100000,
    200000,
    500000,
    1000000,
)

# Official 1978 Gamma World 1st Edition (p. 42) Experience Points for identifying
# and figuring out the use of all 80 catalog artifacts in data/artifacts.json.
ARTIFACT_IDENTIFICATION_XP: dict[str, int] = {
    # Pistols (6)
    "slug-thrower": 200,
    "needler": 400,
    "stun-ray": 500,
    "laser-pistol": 1000,
    "mark-v-blaster": 1500,
    "black-ray-gun": 2000,
    # Rifles (4)
    "stun-rifle": 1000,
    "laser-rifle": 2000,
    "mark-vii-blaster-rifle": 3000,
    "fusion-rifle": 4000,
    # Other Energy Weapons (4)
    "vibro-dagger": 150,
    "vibro-blade": 300,
    "energy-mace": 500,
    "stun-whip": 400,
    # Grenades (8)
    "tear-gas-grenade": 250,
    "stun-grenade": 250,
    "poisonous-gas-grenade": 250,
    "chemical-explosive-grenade": 400,
    "fragmentation-grenade": 250,
    "energy-grenade": 450,
    "photon-grenade": 500,
    "torc-grenade": 750,
    # Bombs & Missiles (16)
    "small-damage-pack": 300,
    "concentrated-damage-pack": 650,
    "fission-bomb": 1700,
    "fusion-bomb": 1000,
    "concussion-bomb": 750,
    "matter-bomb": 800,
    "negation-bomb": 1250,
    "neutron-bomb": 1500,
    "trek-bomb": 1800,
    "mutation-bomb": 1500,
    "micro-missile": 400,
    "mini-missile": 600,
    "surface-missile": 750,
    "neutron-missile": 1500,
    "negation-missile": 1250,
    "fission-missile": 1700,
    # Armor (10)
    "sheath-armor": 300,
    "powered-plate-armor": 650,
    "powered-alloyed-plate-armor": 1000,
    "plastic-armor": 500,
    "energized-armor": 1250,
    "inertia-armor": 1500,
    "powered-scout-armor": 2000,
    "powered-battle-armor": 2000,
    "powered-attack-armor": 2400,
    "powered-assault-armor": 2800,
    # Vehicles (8)
    "civilian-internal-combustion": 500,
    "military-alcohol-combustion": 500,
    "turbine-car": 750,
    "hover-car": 900,
    "flit-car": 1200,
    "environmental-car": 1750,
    "bubble-car": 2500,
    "other-vehicle": 500,
    # Miscellaneous Energy Devices (12)
    "portent": 500,
    "energy-cloak": 400,
    "control-baton": 750,
    "communication-sender": 300,
    "medi-kit": 800,
    "anti-grav-sled": 500,
    "uv-ir-goggles": 150,
    "chemical-energy-cell": 50,
    "solar-energy-cell": 100,
    "hydrogen-energy-cell": 150,
    "atomic-energy-cell": 250,
    "energy-cell-charger": 500,
    # Medical Equipment (12)
    "pain-reducer": 100,
    "mind-booster": 100,
    "sustenance-dose": 100,
    "interra-shot": 100,
    "stim-dose": 100,
    "cur-in-dose": 100,
    "suggestion-change": 100,
    "accelera-dose": 100,
    "anti-radiation-serum": 100,
    "rejuv-chamber": 2500,
    "stasis-chamber": 2500,
    "life-ray": 4000,
}

# Official 1978 Gamma World 1st Edition (p. 42) Robotic Unit identification XP.
ROBOT_IDENTIFICATION_XP: dict[str, int] = {
    "light-cargo-lifter": 900,
    "heavy-cargo-lifter": 2000,
    "small-cargo-transport": 1000,
    "large-cargo-transport": 2100,
    "ecology-bot-agricultural": 800,
    "ecology-bot-wilderness": 900,
    "engineering-bot-standard": 1200,
    "engineering-bot-light-duty": 900,
    "engineering-bot-heavy-duty": 2000,
    "medical-robotoid": 2500,
    "general-household-robotoid": 700,
    "security-robotoid": 2200,
    "supervisory-borg": 1000,
    "defense-attack-borg": 2600,
    "warbot": 5000,
    "death-machine": 10000,
}

# Stationary cybernetic complexes have no identification XP value on p. 42.
_ZERO_XP_IDENTIFIERS: frozenset[str] = frozenset(
    {
        "permanent-cybernetic-installation",
        "think-tank",
    }
)

_ARTIFACT_SLUG_ALIASES: dict[str, str] = {
    "ultra-violet-infra-red-goggles": "uv-ir-goggles",
    "ultraviolet-infrared-goggles": "uv-ir-goggles",
    "plastic-armor-unpowered": "plastic-armor",
    "gas-grenade": "tear-gas-grenade",
    "gas-grenade-tear-gas-stun-or-poisonous-gas": "tear-gas-grenade",
    "rejuvination-chamber": "rejuv-chamber",
    "rejuvenation-chamber": "rejuv-chamber",
}

_CATEGORY_FALLBACK_XP: dict[str, int] = {
    "pistols": 500,
    "rifles": 1500,
    "energy_weapons": 300,
    "grenades": 250,
    "bombs_and_missiles": 750,
    "armor": 1000,
    "vehicles": 750,
    "misc_energy_devices": 300,
    "medical_equipment": 100,
    "robotic_units": 1000,
}

_BONUS_ATTRIBUTE_TABLE: dict[int, tuple[str, str]] = {
    1: ("mental_strength", "Mental Strength"),
    2: ("constitution", "Constitution"),
    3: ("dexterity", "Dexterity"),
    4: ("charisma", "Charisma"),
    5: ("physical_strength", "Physical Strength"),
    6: ("intelligence", "Intelligence"),
}

_PAREN_STRIP_RE = re.compile(r"\([^)]*\)")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
_MAX_ATTRIBUTE_CAP = 18
_MAX_XP_CAP = 10_000_000


def _normalize_slug(value: str) -> str:
    return _NON_ALNUM_RE.sub("-", value.strip().lower()).strip("-")


def get_artifact_identification_xp(
    item_id_or_name: str,
    category: str | None = None,
) -> int:
    """Return official 1978 page 42 identification XP for an artifact or robot."""
    raw = str(item_id_or_name or "").strip()
    candidates: list[str] = []
    if raw:
        full_slug = _normalize_slug(raw)
        if full_slug:
            candidates.append(full_slug)
        stripped_slug = _normalize_slug(_PAREN_STRIP_RE.sub("", raw))
        if stripped_slug and stripped_slug not in candidates:
            candidates.append(stripped_slug)

    for slug in candidates:
        canonical = _ARTIFACT_SLUG_ALIASES.get(slug, slug)
        if canonical in _ZERO_XP_IDENTIFIERS:
            return 0
        if canonical in ARTIFACT_IDENTIFICATION_XP:
            return ARTIFACT_IDENTIFICATION_XP[canonical]
        if canonical in ROBOT_IDENTIFICATION_XP:
            return ROBOT_IDENTIFICATION_XP[canonical]

    if category:
        norm_cat = str(category).strip().lower()
        if norm_cat in _CATEGORY_FALLBACK_XP:
            return _CATEGORY_FALLBACK_XP[norm_cat]
    return 0


def get_milestones_earned(xp: int) -> list[int]:
    """Return all 1978 XP milestones reached at or below ``xp``."""
    safe_xp = max(0, int(xp))
    earned = [milestone for milestone in BASE_XP_MILESTONES if safe_xp >= milestone]
    if safe_xp >= 2_000_000:
        highest_million = (safe_xp // 1_000_000) * 1_000_000
        earned.extend(range(2_000_000, highest_million + 1, 1_000_000))
    return earned


def get_next_milestone(xp: int) -> int:
    """Return the next 1978 XP milestone strictly greater than ``xp``."""
    safe_xp = max(0, int(xp))
    for milestone in BASE_XP_MILESTONES:
        if safe_xp < milestone:
            return milestone
    return ((safe_xp // 1_000_000) + 1) * 1_000_000


def get_experience_status(character: CharacterSheet) -> dict[str, Any]:
    """Compute a character's full 1978 XP milestone progress and pending bonus rolls."""
    xp = max(0, int(character.xp))
    earned_milestones = get_milestones_earned(xp)
    claimed_raw = list(getattr(character, "xp_milestones_claimed", []) or [])
    claimed_set = {int(m) for m in claimed_raw}
    claimed_milestones = sorted(claimed_set)
    pending_milestones = [m for m in earned_milestones if m not in claimed_set]

    prev_milestone = earned_milestones[-1] if earned_milestones else 0
    next_milestone = get_next_milestone(xp)
    xp_to_next = max(0, next_milestone - xp)
    span = max(1, next_milestone - prev_milestone)
    progress_pct = round(min(100.0, max(0.0, ((xp - prev_milestone) / span) * 100.0)), 1)

    xp_to_hit_bonus = int(getattr(character, "xp_to_hit_bonus", 0) or 0)
    xp_non_energy_dmg_per_die = int(getattr(character, "xp_non_energy_dmg_per_die", 0) or 0)
    bonus_history = [dict(entry) for entry in (getattr(character, "xp_bonus_history", []) or [])]

    return {
        "xp": xp,
        "earned_milestones": earned_milestones,
        "claimed_milestones": claimed_milestones,
        "pending_milestones": pending_milestones,
        "pending_count": len(pending_milestones),
        "prev_milestone": prev_milestone,
        "next_milestone": next_milestone,
        "xp_to_next": xp_to_next,
        "progress_pct": progress_pct,
        "xp_to_hit_bonus": xp_to_hit_bonus,
        "xp_non_energy_dmg_per_die": xp_non_energy_dmg_per_die,
        "bonus_history": bonus_history,
    }


def roll_experience_bonus(
    character: CharacterSheet,
    data: GameData | None = None,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Roll 1d10 on the 1978 Experience Bonus Matrix for the next pending milestone."""
    status = get_experience_status(character)
    pending = status["pending_milestones"]
    if not pending:
        raise ValueError("No pending experience milestones available to roll.")

    milestone = int(pending[0])
    generator = rng if rng is not None else random.Random()
    roll = roll_dice(1, 10, rng=generator)

    updated_attrs = character.attributes
    xp_to_hit_bonus = int(getattr(character, "xp_to_hit_bonus", 0) or 0)
    xp_non_energy_dmg_per_die = int(getattr(character, "xp_non_energy_dmg_per_die", 0) or 0)

    attribute_name: str | None = None
    applied = True

    if roll in _BONUS_ATTRIBUTE_TABLE:
        attr_key, attr_label = _BONUS_ATTRIBUTE_TABLE[roll]
        attribute_name = attr_key
        old_value = int(getattr(character.attributes, attr_key))
        if old_value < _MAX_ATTRIBUTE_CAP:
            new_value = old_value + 1
            updated_attrs = character.attributes.model_copy(update={attr_key: new_value})
            effect = f"+1 {attr_label}"
            summary = (
                f"Milestone {milestone:,} XP (1d10={roll}): "
                f"{attr_label} increased from {old_value} to {new_value}."
            )
        else:
            new_value = old_value
            applied = False
            effect = f"{attr_label} at cap (18) — no bonus"
            summary = (
                f"Milestone {milestone:,} XP (1d10={roll}): {attr_label} is already {old_value} "
                f"(cap {_MAX_ATTRIBUTE_CAP} reached; no bonus and no reroll per 1978 p.42)."
            )
    elif roll in (7, 8):
        old_value = xp_to_hit_bonus
        new_value = min(50, old_value + 1)
        applied = new_value > old_value
        xp_to_hit_bonus = new_value
        effect = "+1 on physical combat to-hit rolls"
        summary = (
            f"Milestone {milestone:,} XP (1d10={roll}): "
            f"+1 on physical combat to-hit rolls (total +{new_value})."
        )
    else:
        old_value = xp_non_energy_dmg_per_die
        new_value = min(50, old_value + 1)
        applied = new_value > old_value
        xp_non_energy_dmg_per_die = new_value
        effect = "+1 damage per die with non-energy weapons"
        summary = (
            f"Milestone {milestone:,} XP (1d10={roll}): "
            f"+1 damage per die with non-energy weapons (total +{new_value}/die)."
        )

    attrs_data = data.attributes if isinstance(data, GameData) else None
    recomputed_modifiers = compute_derived_modifiers(
        updated_attrs,
        character.character_type,
        attrs_data,
    )

    bonus_result: dict[str, Any] = {
        "milestone": milestone,
        "roll": roll,
        "effect": effect,
        "applied": applied,
        "attribute": attribute_name,
        "old_value": old_value,
        "new_value": new_value,
        "summary": summary,
    }

    claimed_next = sorted({*status["claimed_milestones"], milestone})
    history_next = [*status["bonus_history"], bonus_result]

    updated_character = character.model_copy(
        update={
            "attributes": updated_attrs,
            "modifiers": recomputed_modifiers,
            "xp_milestones_claimed": claimed_next,
            "xp_to_hit_bonus": xp_to_hit_bonus,
            "xp_non_energy_dmg_per_die": xp_non_energy_dmg_per_die,
            "xp_bonus_history": history_next,
        }
    )
    return bonus_result, updated_character


def award_experience(
    character: CharacterSheet,
    amount: int,
    reason: str = "",
) -> tuple[dict[str, Any], CharacterSheet]:
    """Award positive experience points to a character and return updated milestone status."""
    if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
        raise ValueError(f"Experience award amount must be a positive integer, got {amount!r}.")

    new_xp = min(_MAX_XP_CAP, max(0, int(character.xp)) + amount)
    cleaned_reason = (reason or "").strip()
    updated_character = character.model_copy(update={"xp": new_xp})
    exp_status = get_experience_status(updated_character)

    result: dict[str, Any] = {
        "xp_awarded": amount,
        "new_xp": new_xp,
        "reason": cleaned_reason,
        "experience_status": exp_status,
    }
    return result, updated_character
