"""Pure-Python tactical range bands, maneuvers, and battlefield props for 1E Combat Arena."""

from __future__ import annotations

import copy
import random
import re
from typing import Any

from app.engine.dice import parse_and_roll, roll_individual

RANGE_BANDS: tuple[str, ...] = ("melee", "mid", "long")

RANGE_BAND_META: dict[str, dict[str, Any]] = {
    "melee": {
        "id": "melee",
        "index": 0,
        "label": "Close / Melee",
        "short_label": "Melee",
        "distance": "0–5m",
        "description": "Blade reach and grapple range. Melee strikes land cleanly; longarms feel cramped (-1).",
    },
    "mid": {
        "id": "mid",
        "index": 1,
        "label": "Mid Range",
        "short_label": "Mid",
        "distance": "15–30m",
        "description": "Prime fire-lane sweet spot (+1 ranged To-Hit). Melee attackers must lunge to close (-1).",
    },
    "long": {
        "id": "long",
        "index": 2,
        "label": "Long Range",
        "short_label": "Long",
        "distance": "60m+",
        "description": "Open killing ground. Rifles and bows hold steady; short-range arms suffer -2 and pure melee foes must sprint.",
    },
}

MANEUVER_ORDER: tuple[str, ...] = (
    "advance_charge",
    "take_cover",
    "aim_steady",
    "fall_back",
)

MANEUVER_SPECS: dict[str, dict[str, Any]] = {
    "advance_charge": {
        "id": "advance_charge",
        "name": "Advance / Charge",
        "label": "Advance / Charge",
        "icon": "⚔",
        "summary": "Close 1 range band. Grants +1 hit and +2 dmg on your next melee swing, at -1 AC until your next turn.",
        "effect_tags": ["Close 1 Band", "+1 Melee Hit", "+2 Melee Dmg", "-1 AC (1T)"],
    },
    "take_cover": {
        "id": "take_cover",
        "name": "Take Biome Cover",
        "label": "Take Cover",
        "icon": "🛡",
        "summary": "Hunker behind nearby terrain for +2 Cover AC for 2 rounds.",
        "effect_tags": ["+2 Cover AC (2T)"],
    },
    "aim_steady": {
        "id": "aim_steady",
        "name": "Aim Steady",
        "label": "Aim Steady",
        "icon": "◎",
        "summary": "Brace sights or focus psionic intent for +2 To-Hit on your next ranged or mental attack.",
        "effect_tags": ["+2 Ranged/Mental Hit"],
    },
    "fall_back": {
        "id": "fall_back",
        "name": "Fall Back & Kite",
        "label": "Fall Back",
        "icon": "↩",
        "summary": "Open 1 range band and gain +1 evasion AC this round. Needs DX check (2d6+mod ≥ 7) from Melee unless a living robot guards the line.",
        "effect_tags": ["Open 1 Band", "+1 Evasion AC (1T)", "DX Check from Melee"],
    },
}

TERRAIN_PROP_CATALOG: dict[str, list[dict[str, Any]]] = {
    "vault": [
        {
            "id": "vault_plasma_conduit",
            "name": "Ruptured Plasma Conduit",
            "icon": "⚡",
            "kind": "damage_aoe",
            "damage_dice": "2d6+2",
            "summary": "Sever live ancient conduit: 2d6+2 arc damage to up to 2 foes (respects Energy Screens).",
            "flavor": "Violet discharge whips across the Vault deck as exposed busbars detonate in a shower of ozone sparks.",
        },
        {
            "id": "vault_blast_door",
            "name": "Hydraulic Bulkhead",
            "icon": "🛡",
            "kind": "cover",
            "summary": "Drop the emergency shutter frame for +2 Cover AC for 2 rounds.",
            "flavor": "Rusted pistons groan alive, slamming a scarred duralloy lip between you and incoming fire.",
        },
    ],
    "ruins": [
        {
            "id": "ruins_unstable_girder",
            "name": "Unstable I-Beam Girder",
            "icon": "🏗",
            "kind": "damage_single",
            "damage_dice": "2d6+1",
            "push_band": True,
            "summary": "Topple corroded steel for 2d6+1 crushing damage and push target back 1 range band.",
            "flavor": "One sharp kick snaps the oxidized rivet pin and sends a rusted beam crashing down across the rubble.",
        },
        {
            "id": "ruins_rubble_dust",
            "name": "Collapsed Masonry Dust",
            "icon": "🌫",
            "kind": "blind",
            "summary": "Kick up choking plaster clouds: -2 enemy To-Hit for 2 rounds.",
            "flavor": "Dry concrete powder billows into a blinding amber haze, breaking every hostile sightline.",
        },
    ],
    "radioactive_zones": [
        {
            "id": "rad_isotope_drum",
            "name": "Leaking Isotope Drum",
            "icon": "☢",
            "kind": "damage_aoe",
            "damage_dice": "2d6+2",
            "summary": "Puncture glowing waste cask: 2d6+2 caustic burst to up to 2 foes (respects Energy Screens).",
            "flavor": "Sickly green vapor erupts from the split barrel, searing exposed flesh and scorching alloy plating.",
        },
        {
            "id": "rad_lead_slab",
            "name": "Lead-Lined Shield Slab",
            "icon": "🧱",
            "kind": "cover",
            "summary": "Duck behind pre-cataclysm shielding for +2 Cover AC for 2 rounds.",
            "flavor": "You slip behind a cracked containment plate heavy enough to soak shrapnel and stray beams alike.",
        },
    ],
    "forest": [
        {
            "id": "forest_deadfall_snag",
            "name": "Rotted Deadfall Snag",
            "icon": "🌲",
            "kind": "damage_single",
            "damage_dice": "2d6",
            "push_band": True,
            "summary": "Release tensioned mutant timber for 2d6 damage and shove target back 1 range band.",
            "flavor": "A taut ironbark bough whips loose and snaps downward like a siege arm across the clearing.",
        },
        {
            "id": "forest_spore_pods",
            "name": "Dry Spore Pods",
            "icon": "🍄",
            "kind": "blind",
            "summary": "Rupture dense puffball cluster: -2 enemy To-Hit for 2 rounds.",
            "flavor": "Ochre spores explode across the brush, coating lenses and stinging eyes in a swirling fog.",
        },
    ],
    "water_areas": [
        {
            "id": "water_silt_geyser",
            "name": "Murky Silt Geyser",
            "icon": "🌊",
            "kind": "blind",
            "summary": "Churn opaque brine spray across the shore: -2 enemy To-Hit for 2 rounds.",
            "flavor": "A churning sheet of brackish mud and foam blinds the shoreline in thick spray.",
        },
        {
            "id": "water_arcing_buoy",
            "name": "Shorting Marker Buoy",
            "icon": "⚡",
            "kind": "damage_aoe",
            "damage_dice": "2d6",
            "summary": "Trip a waterlogged battery beacon: 2d6 shock to up to 2 foes (respects Energy Screens).",
            "flavor": "Blue static crackles across the wet shallows as the ancient buoy dumps its capacitor bank.",
        },
    ],
    "desert": [
        {
            "id": "desert_glass_glare",
            "name": "Fused Glass Reflector",
            "icon": "☀",
            "kind": "blind",
            "summary": "Angle a vitrified shard into the glare: -2 enemy To-Hit for 2 rounds.",
            "flavor": "A harsh shaft of sun bounces off melted sand-glass straight into your enemies' optics.",
        },
        {
            "id": "desert_dune_berm",
            "name": "Hardpan Dune Berm",
            "icon": "🏜",
            "kind": "cover",
            "summary": "Drop behind a wind-scoured ridge for +2 Cover AC for 2 rounds.",
            "flavor": "You slide below the baked crust rim as sand whistles past the ridge overhead.",
        },
    ],
    "mountains": [
        {
            "id": "mountains_scree_slide",
            "name": "Loose Scree Ledge",
            "icon": "🪨",
            "kind": "damage_aoe",
            "damage_dice": "2d6+1",
            "summary": "Dislodge a shale cascade: 2d6+1 damage to up to 2 foes (respects Energy Screens).",
            "flavor": "A single boot-strike unleashes a roaring cataract of razor-edged slate down the slope.",
        },
        {
            "id": "mountains_granite_outcrop",
            "name": "Granite Outcrop",
            "icon": "⛰",
            "kind": "cover",
            "summary": "Anchor behind jagged crag stone for +2 Cover AC for 2 rounds.",
            "flavor": "Solid bedrock absorbs the volley as chips of granite ricochet into the mountain wind.",
        },
    ],
    "clear": [
        {
            "id": "clear_wreck_hull",
            "name": "Rusting Wreck Hull",
            "icon": "🚗",
            "kind": "cover",
            "summary": "Vault behind a gutted chassis for +2 Cover AC for 2 rounds.",
            "flavor": "Pitted pre-cataclysm fender steel rings loudly as you brace tightly against the hulk.",
        },
        {
            "id": "clear_brush_flare",
            "name": "Parched Alkali Flare",
            "icon": "🔥",
            "kind": "damage_single",
            "damage_dice": "2d6",
            "push_band": True,
            "summary": "Ignite a dry fuel seep: 2d6 burn damage and drive target back 1 range band.",
            "flavor": "A grease-soaked patch of scrub flashes white-hot, forcing your foe staggering backward.",
        },
    ],
}

_PROP_LOOKUP: dict[str, tuple[str, dict[str, Any]]] = {
    prop["id"]: (terrain_key, prop)
    for terrain_key, props in TERRAIN_PROP_CATALOG.items()
    for prop in props
}

_TERRAIN_ALIASES: dict[str, str] = {
    "vault": "vault",
    "ruin": "ruins",
    "ruins": "ruins",
    "radioactive": "radioactive_zones",
    "radioactive_zone": "radioactive_zones",
    "radioactive_zones": "radioactive_zones",
    "radiation": "radioactive_zones",
    "deadzone": "radioactive_zones",
    "forest": "forest",
    "woods": "forest",
    "jungle": "forest",
    "water": "water_areas",
    "water_area": "water_areas",
    "water_areas": "water_areas",
    "swamp": "water_areas",
    "river": "water_areas",
    "floodplain": "water_areas",
    "desert": "desert",
    "wastes": "desert",
    "mountain": "mountains",
    "mountains": "mountains",
    "hills": "mountains",
    "ridge": "mountains",
    "clear": "clear",
    "plains": "clear",
    "wasteland": "clear",
}

_RANGED_WEAPON_CATEGORIES: frozenset[str] = frozenset(
    {
        "bows",
        "crossbows",
        "grenades",
        "bombs_and_missiles",
        "guns",
        "pistols",
        "rifles",
        "energy_weapons",
        "firearms",
        "ranged",
        "thrown",
    }
)

_NON_OFFENSIVE_ABILITY_SKIP: tuple[str, ...] = (
    "resistance",
    "immunity",
    "immune",
    "reflection",
    "detection",
    "avoidance",
    "armor",
    "carapace",
    "habitat",
    "appearance",
)

_RANGED_CREATURE_TOKENS: tuple[str, ...] = (
    "laser",
    "blaster",
    "rifle",
    "pistol",
    "bow",
    "arrow",
    "bolt",
    "dart",
    "spit",
    "spore",
    "gas cloud",
    "radiation beam",
    "radiation blast",
    "radiation burst",
    "radiation eyes",
    "radiated eyes",
    "heat beam",
    "mental blast",
    "psychic blast",
    "psionic blast",
    "life leech",
    "death field",
    "cryokinesis",
    "pyrokinesis",
    "shoot",
    "hurl",
    "ranged",
    "energy beam",
    "acid stream",
    "acid spray",
    "lightning",
    "electric arc",
)


def _normalize_terrain_key(terrain: str | None, *, is_vault_delve: bool = False) -> str:
    if is_vault_delve:
        return "vault"
    raw = str(terrain or "clear").strip().lower().replace("-", "_").replace(" ", "_")
    return _TERRAIN_ALIASES.get(raw, raw if raw in TERRAIN_PROP_CATALOG else "clear")


def _normalize_range_band(range_band: str | None) -> str | None:
    if range_band is None:
        return None
    normalized = str(range_band).strip().lower()
    if not normalized:
        return None
    if normalized not in RANGE_BANDS:
        raise ValueError(
            f"Invalid range_band '{range_band}'. Expected one of: {', '.join(RANGE_BANDS)}."
        )
    return normalized


def _step_band_closer(band: str) -> str:
    idx = RANGE_BANDS.index(band)
    return RANGE_BANDS[max(0, idx - 1)]


def _step_band_farther(band: str) -> str:
    idx = RANGE_BANDS.index(band)
    return RANGE_BANDS[min(len(RANGE_BANDS) - 1, idx + 1)]


def _dx_modifier(dx_score: int) -> int:
    """Canonical 1978 Gamma World 1E Dexterity modifier (DX > 15: +1/pt; DX < 6: -1/pt)."""
    if dx_score > 15:
        return dx_score - 15
    if dx_score < 6:
        return -(6 - dx_score)
    return 0


def _weapon_field(weapon: Any, key: str, default: Any = None) -> Any:
    if weapon is None:
        return default
    if isinstance(weapon, dict):
        return weapon.get(key, default)
    return getattr(weapon, key, default)


def _is_ranged_weapon(weapon: Any | None) -> tuple[bool, int]:
    if weapon is None:
        return False, 0
    raw_range = _weapon_field(weapon, "range_m")
    try:
        range_m = max(0, int(raw_range)) if raw_range is not None else 0
    except (TypeError, ValueError):
        range_m = 0

    is_ranged_flag = bool(_weapon_field(weapon, "is_ranged", False))
    category = str(
        _weapon_field(weapon, "category") or _weapon_field(weapon, "weapon_category") or ""
    ).strip().lower()
    weapon_name = str(_weapon_field(weapon, "name") or "").strip().lower()
    if is_ranged_flag or category in _RANGED_WEAPON_CATEGORIES:
        return True, range_m
    if any(
        tok in weapon_name
        for tok in ("bow", "crossbow", "pistol", "rifle", "blaster", "grenade", "gun", "laser", "sling", "dart")
    ):
        return True, range_m
    return False, range_m


_RANGED_CREATURE_RE = re.compile(
    r"\b(" + "|".join(re.escape(tok) for tok in _RANGED_CREATURE_TOKENS) + r")\b",
    re.IGNORECASE,
)


def _creature_has_ranged_capability(
    creature: dict[str, Any],
    *,
    profile: dict[str, Any] | None = None,
) -> bool:
    # Prefer authoritative structured attacks when present so defensive phrases like
    # "protected against lasers" or "bolts when cornered" never misclassify melee beasts.
    attack_sources: list[dict[str, Any]] = []
    if isinstance(profile, dict) and isinstance(profile.get("attacks"), list) and profile["attacks"]:
        attack_sources.extend(a for a in profile["attacks"] if isinstance(a, dict))
    else:
        raw_cp = creature.get("combat_profile")
        if isinstance(raw_cp, dict) and isinstance(raw_cp.get("attacks"), list) and raw_cp["attacks"]:
            attack_sources.extend(a for a in raw_cp["attacks"] if isinstance(a, dict))

    if attack_sources:
        for atk in attack_sources:
            atk_type = str(atk.get("attack_type") or "").strip().lower()
            flavor_kind = str(atk.get("flavor_kind") or "").strip().lower()
            if atk_type in ("ranged", "mental", "energy"):
                return True
            if flavor_kind in ("laser", "energy", "radiation", "psychic", "spit", "spore"):
                return True
        return False

    chunks: list[str] = []
    for ability in creature.get("special_abilities") or []:
        if isinstance(ability, dict):
            ab_name = str(ability.get("name") or "")
            ab_desc = str(ability.get("description") or "")
            ab_name_low = ab_name.lower()
            if any(skip in ab_name_low for skip in _NON_OFFENSIVE_ABILITY_SKIP):
                continue
            chunks.append(f"{ab_name}: {ab_desc}")
        else:
            chunks.append(str(ability))

    desc = str(creature.get("description") or "")
    if desc:
        chunks.append(desc)

    combined = " ".join(chunks)
    return bool(_RANGED_CREATURE_RE.search(combined))


def _apply_screen_to_target(
    damage: int,
    target_hp: int,
    screen_hp: int,
) -> tuple[int, int, int, bool]:
    safe_screen = max(0, int(screen_hp or 0))
    safe_damage = max(0, int(damage or 0))
    absorbed = min(safe_screen, safe_damage)
    new_screen = safe_screen - absorbed
    hull_dmg = safe_damage - absorbed
    new_hp = max(0, int(target_hp) - hull_dmg)
    return absorbed, new_screen, new_hp, new_hp <= 0


def _pick_living_target_indices(
    monsters: list[dict[str, Any]],
    target_index: int,
    limit: int,
) -> list[int]:
    """Return list positions (0-based into monsters) of up to `limit` living targets."""
    living_positions = [
        pos
        for pos, mon in enumerate(monsters)
        if mon.get("alive", True)
        and int(mon.get("current_hp", mon.get("hp", mon.get("max_hp", 0))) or 0) > 0
    ]
    if not living_positions:
        return []

    first_pos: int | None = None
    for pos in living_positions:
        mon_index = monsters[pos].get("index")
        if mon_index is not None and int(mon_index) == int(target_index):
            first_pos = pos
            break
    if first_pos is None and 0 <= target_index < len(monsters) and target_index in living_positions:
        first_pos = target_index
    if first_pos is None:
        first_pos = living_positions[0]

    ordered = [first_pos] + [p for p in living_positions if p != first_pos]
    return ordered[: max(1, limit)]


def build_tactical_arena_context(
    *,
    terrain: str | None = None,
    weather_id: str | None = None,
    scene_image: str | None = None,
    is_vault_delve: bool = False,
    vault_room_role: str | None = None,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Build initial Tactical Combat Arena state (range band, maneuvers, 2 terrain props)."""
    generator = rng if rng is not None else random.Random()
    terrain_key = _normalize_terrain_key(terrain, is_vault_delve=is_vault_delve)
    role_clean = str(vault_room_role or "").strip().lower()

    if terrain_key == "vault":
        initial_band = "melee" if role_clean in ("entry", "core") else "mid"
    elif terrain_key in ("ruins", "forest"):
        initial_band = "mid"
    else:
        initial_band = generator.choice(("mid", "long"))

    props = []
    for raw_prop in TERRAIN_PROP_CATALOG.get(terrain_key, TERRAIN_PROP_CATALOG["clear"])[:2]:
        prop_copy = copy.deepcopy(raw_prop)
        prop_copy["used"] = False
        props.append(prop_copy)

    return {
        "range_band": initial_band,
        "range_band_meta": copy.deepcopy(RANGE_BAND_META[initial_band]),
        "range_bands": [copy.deepcopy(RANGE_BAND_META[b]) for b in RANGE_BANDS],
        "maneuvers": [copy.deepcopy(MANEUVER_SPECS[k]) for k in MANEUVER_ORDER],
        "terrain_props": props,
        "terrain_key": terrain_key,
        "weather_id": weather_id,
        "scene_image": scene_image,
        "is_vault_delve": bool(is_vault_delve),
        "vault_room_role": role_clean or None,
    }


def compute_weapon_range_modifiers(
    weapon: Any | None,
    range_band: str | None,
) -> dict[str, Any]:
    """Compute attack modifier and optional lunge closure for a weapon at a given range band."""
    band = _normalize_range_band(range_band)
    if band is None:
        return {"hit_mod": 0, "closed_to_band": None, "note": None}

    is_ranged, range_m = _is_ranged_weapon(weapon)
    if not is_ranged:
        if band == "melee":
            return {"hit_mod": 0, "closed_to_band": None, "note": None}
        if band == "mid":
            return {
                "hit_mod": -1,
                "closed_to_band": "melee",
                "note": "Melee lunge closed Mid -> Melee (-1 To-Hit)",
            }
        return {
            "hit_mod": -2,
            "closed_to_band": "mid",
            "note": "Sprint lunge closed Long -> Mid (-2 To-Hit)",
        }

    # Ranged weapon rules
    if band == "melee":
        if range_m > 25:
            return {
                "hit_mod": -1,
                "closed_to_band": None,
                "note": "Longarm cramped in Melee (-1 To-Hit)",
            }
        return {
            "hit_mod": 0,
            "closed_to_band": None,
            "note": "Sidearm point-blank in Melee (0)",
        }
    if band == "mid":
        return {
            "hit_mod": 1,
            "closed_to_band": None,
            "note": "Ideal Mid Range sweet spot (+1 To-Hit)",
        }
    # Long range
    if range_m >= 40:
        return {
            "hit_mod": 0,
            "closed_to_band": None,
            "note": "Long-range sightline (0)",
        }
    return {
        "hit_mod": -2,
        "closed_to_band": None,
        "note": "Short-range weapon stretched at Long Range (-2 To-Hit)",
    }


def compute_monster_range_modifiers(
    creature: dict[str, Any],
    range_band: str | None,
    *,
    profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute attack penalty and closing movement for a creature at a given range band."""
    band = _normalize_range_band(range_band)
    if band is None or band == "melee":
        return {"hit_mod": 0, "new_band": band, "note": None}

    if _creature_has_ranged_capability(creature, profile=profile):
        return {"hit_mod": 0, "new_band": band, "note": None}

    name = str(creature.get("name") or "The creature").strip()
    if band == "long":
        return {
            "hit_mod": -2,
            "new_band": "mid",
            "note": f"{name} charges from Long -> Mid (-2 To-Hit while closing).",
        }
    return {
        "hit_mod": -1,
        "new_band": "melee",
        "note": f"{name} closes from Mid -> Melee (-1 To-Hit while lunging).",
    }


def resolve_combat_maneuver(
    *,
    maneuver: str,
    range_band: str,
    character_name: str = "Explorer",
    character_dx: int = 10,
    has_living_companion: bool = False,
    terrain_label: str = "Wasteland",
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Resolve one of the 4 tactical combat maneuvers deterministically."""
    generator = rng if rng is not None else random.Random()
    clean_maneuver = str(maneuver or "").strip().lower()
    if clean_maneuver not in MANEUVER_SPECS:
        raise ValueError(
            f"Unknown maneuver '{maneuver}'. Expected one of: {', '.join(MANEUVER_ORDER)}."
        )
    band = _normalize_range_band(range_band)
    if band is None:
        raise ValueError("range_band is required for combat maneuvers.")

    actor = (character_name or "Explorer").strip() or "Explorer"
    safe_terrain = (terrain_label or "Wasteland").strip() or "Wasteland"
    spec = MANEUVER_SPECS[clean_maneuver]

    new_band = band
    success = True
    ac_bonus = 0
    ac_penalty = 0
    cover_turns = 0
    hit_bonus = 0
    damage_bonus = 0
    stance_label = "Ready"
    roll_detail = "Automatic"
    summary = ""
    flavor = ""
    floating_chips: list[dict[str, str]] = []

    if clean_maneuver == "advance_charge":
        new_band = _step_band_closer(band)
        ac_penalty = 1
        hit_bonus = 1
        damage_bonus = 2
        stance_label = "Charging"
        if new_band != band:
            summary = (
                f"{actor} charges from {RANGE_BAND_META[band]['short_label']} -> "
                f"{RANGE_BAND_META[new_band]['short_label']} (+1 melee hit, +2 melee dmg, -1 AC)."
            )
            flavor = f"{actor} drives hard across the {safe_terrain.lower()}, closing the gap recklessly."
        else:
            summary = (
                f"{actor} presses an all-out Melee charge (+1 melee hit, +2 melee dmg, -1 AC)."
            )
            flavor = f"{actor} throws caution to the wind, lunging deep inside the foe's guard."
        floating_chips = [
            {"target": "player", "text": "+1 HIT / +2 DMG", "tone": "gold"},
            {"target": "player", "text": "-1 AC", "tone": "warn"},
        ]

    elif clean_maneuver == "take_cover":
        ac_bonus = 2
        cover_turns = 2
        stance_label = "In Cover"
        summary = f"{actor} takes {safe_terrain} cover (+2 Cover AC for 2 rounds)."
        flavor = f"{actor} drops low behind jagged {safe_terrain.lower()} shelter, shrinking their silhouette."
        floating_chips = [{"target": "player", "text": "+2 COVER AC (2T)", "tone": "barrier"}]

    elif clean_maneuver == "aim_steady":
        hit_bonus = 2
        stance_label = "Aiming"
        summary = f"{actor} steadies their aim (+2 To-Hit on next ranged or mental attack)."
        flavor = f"{actor} exhales slowly, locking onto the target's vital core."
        floating_chips = [{"target": "player", "text": "+2 AIM", "tone": "ok"}]

    else:  # fall_back
        if band == "melee":
            if has_living_companion:
                new_band = "mid"
                success = True
                ac_bonus = 1
                stance_label = "Disengaged"
                roll_detail = "Auto-success (companion robot holds the line)"
                summary = (
                    f"{actor} breaks from Melee -> Mid behind their companion robot "
                    "(+1 evasion AC this round)."
                )
                flavor = f"Metallic footsteps lock down the front as {actor} vaults cleanly back into Mid range."
                floating_chips = [
                    {"target": "player", "text": "DISENGAGED -> MID", "tone": "ok"},
                    {"target": "player", "text": "+1 EVADE AC", "tone": "barrier"},
                ]
            else:
                dx_mod = _dx_modifier(int(character_dx))
                dice = roll_individual(2, 6, rng=generator)
                total = sum(dice) + dx_mod
                roll_detail = f"2d6 {dice} + DX mod ({dx_mod:+d}) = {total} vs 7+"
                if total >= 7:
                    new_band = "mid"
                    success = True
                    ac_bonus = 1
                    stance_label = "Disengaged"
                    summary = (
                        f"{actor} disengages Melee -> Mid ({roll_detail}; +1 evasion AC this round)."
                    )
                    flavor = f"{actor} rolls clear of swinging jaws, buying precious breathing room."
                    floating_chips = [
                        {"target": "player", "text": "FALL BACK -> MID", "tone": "ok"},
                        {"target": "player", "text": "+1 EVADE AC", "tone": "barrier"},
                    ]
                else:
                    new_band = "melee"
                    success = False
                    ac_bonus = 0
                    stance_label = "Pinned"
                    summary = f"{actor} fails to disengage from Melee ({roll_detail})."
                    flavor = f"{actor} tries to peel back, but hostile pressure pins them in close quarters."
                    floating_chips = [{"target": "player", "text": "PINNED!", "tone": "danger"}]
        else:
            new_band = _step_band_farther(band)
            success = True
            ac_bonus = 1
            stance_label = "Kiting"
            roll_detail = "Auto-success (clear distance)"
            if new_band != band:
                summary = (
                    f"{actor} kites from {RANGE_BAND_META[band]['short_label']} -> "
                    f"{RANGE_BAND_META[new_band]['short_label']} (+1 evasion AC this round)."
                )
            else:
                summary = f"{actor} holds Long Range perimeter (+1 evasion AC this round)."
            flavor = f"{actor} backpedals swiftly across the {safe_terrain.lower()}, widening the killing field."
            floating_chips = [
                {"target": "player", "text": f"-> {RANGE_BAND_META[new_band]['short_label'].upper()}", "tone": "ok"},
                {"target": "player", "text": "+1 EVADE AC", "tone": "barrier"},
            ]

    return {
        "maneuver": clean_maneuver,
        "maneuver_name": spec["name"],
        "previous_range_band": band,
        "new_range_band": new_band,
        "success": success,
        "ac_bonus": ac_bonus,
        "ac_penalty": ac_penalty,
        "cover_turns": cover_turns,
        "hit_bonus": hit_bonus,
        "damage_bonus": damage_bonus,
        "stance_label": stance_label,
        "roll_detail": roll_detail,
        "summary": summary,
        "flavor": flavor,
        "floating_chips": floating_chips,
    }


def resolve_terrain_prop(
    *,
    prop_id: str,
    terrain: str | None = None,
    is_vault_delve: bool = False,
    range_band: str = "mid",
    living_monsters: list[dict[str, Any]] | None = None,
    target_index: int = 0,
    character_name: str = "Explorer",
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Trigger a 1-use clickable battlefield prop without mutating input monster dicts."""
    clean_prop_id = str(prop_id or "").strip().lower()
    if clean_prop_id not in _PROP_LOOKUP:
        raise ValueError(f"Unknown terrain prop '{prop_id}'.")

    band = _normalize_range_band(range_band) or "mid"
    generator = rng if rng is not None else random.Random()
    prop_terrain_key, prop = _PROP_LOOKUP[clean_prop_id]
    terrain_key = (
        _normalize_terrain_key(terrain, is_vault_delve=is_vault_delve)
        if terrain is not None or is_vault_delve
        else prop_terrain_key
    )
    actor = (character_name or "Explorer").strip() or "Explorer"
    kind = str(prop["kind"])
    prop_name = str(prop["name"])

    monsters = copy.deepcopy(living_monsters) if living_monsters is not None else []
    affected_monsters: list[dict[str, Any]] = []
    floating_chips: list[dict[str, str]] = []
    new_band = band
    ac_bonus = 0
    cover_turns = 0
    enemy_hit_penalty = 0
    enemy_blind_turns = 0
    total_damage = 0
    hull_damage = 0
    screen_absorbed = 0
    summary = ""

    if kind == "damage_aoe":
        dice_expr = str(prop.get("damage_dice") or "2d6")
        positions = _pick_living_target_indices(monsters, target_index, limit=2)
        parts: list[str] = []
        for pos in positions:
            mon = monsters[pos]
            rolled = parse_and_roll(dice_expr, rng=generator)
            raw_dmg = max(1, rolled.total)
            prev_hp = int(mon.get("current_hp", mon.get("hp", mon.get("max_hp", 0))) or 0)
            prev_scr = max(0, int(mon.get("energy_screen_hp", 0) or 0))
            scr_abs, new_scr, new_hp, defeated = _apply_screen_to_target(raw_dmg, prev_hp, prev_scr)
            dealt_hull = max(0, prev_hp - new_hp)

            mon["energy_screen_hp"] = new_scr
            mon["current_hp"] = new_hp
            if "hp" in mon:
                mon["hp"] = new_hp
            mon["alive"] = not defeated

            total_damage += raw_dmg
            hull_damage += dealt_hull
            screen_absorbed += scr_abs
            mon_label = str(mon.get("label") or f"Foe #{mon.get('index', pos + 1)}")
            affected_monsters.append(
                {
                    "index": int(mon.get("index", pos + 1)),
                    "label": mon_label,
                    "raw_damage": raw_dmg,
                    "hull_damage": dealt_hull,
                    "screen_absorbed": scr_abs,
                    "new_hp": new_hp,
                    "new_energy_screen_hp": new_scr,
                    "defeated": defeated,
                }
            )
            if scr_abs > 0:
                parts.append(f"{mon_label}: {dealt_hull} HP ({scr_abs} absorbed by screen)")
                floating_chips.append({"target": "enemy", "text": f"SCREEN -{scr_abs}", "tone": "barrier"})
            else:
                parts.append(f"{mon_label}: {dealt_hull} HP")
            if dealt_hull > 0:
                floating_chips.append({"target": "enemy", "text": f"-{dealt_hull} HP", "tone": "danger"})
            if defeated:
                floating_chips.append({"target": "enemy", "text": "DEFEATED!", "tone": "gold"})

        if parts:
            summary = f"{actor} triggers {prop_name} ({dice_expr}): {', '.join(parts)}."
        else:
            summary = f"{actor} triggers {prop_name}, but no standing foes remain in the blast zone."

    elif kind == "damage_single":
        dice_expr = str(prop.get("damage_dice") or "2d6")
        positions = _pick_living_target_indices(monsters, target_index, limit=1)
        if positions:
            pos = positions[0]
            mon = monsters[pos]
            rolled = parse_and_roll(dice_expr, rng=generator)
            raw_dmg = max(1, rolled.total)
            prev_hp = int(mon.get("current_hp", mon.get("hp", mon.get("max_hp", 0))) or 0)
            prev_scr = max(0, int(mon.get("energy_screen_hp", 0) or 0))
            scr_abs, new_scr, new_hp, defeated = _apply_screen_to_target(raw_dmg, prev_hp, prev_scr)
            dealt_hull = max(0, prev_hp - new_hp)

            mon["energy_screen_hp"] = new_scr
            mon["current_hp"] = new_hp
            if "hp" in mon:
                mon["hp"] = new_hp
            mon["alive"] = not defeated

            total_damage = raw_dmg
            hull_damage = dealt_hull
            screen_absorbed = scr_abs
            mon_label = str(mon.get("label") or f"Foe #{mon.get('index', pos + 1)}")
            affected_monsters.append(
                {
                    "index": int(mon.get("index", pos + 1)),
                    "label": mon_label,
                    "raw_damage": raw_dmg,
                    "hull_damage": dealt_hull,
                    "screen_absorbed": scr_abs,
                    "new_hp": new_hp,
                    "new_energy_screen_hp": new_scr,
                    "defeated": defeated,
                }
            )
            if prop.get("push_band"):
                new_band = _step_band_farther(band)
            push_note = (
                f" Pushes range {RANGE_BAND_META[band]['short_label']} -> {RANGE_BAND_META[new_band]['short_label']}."
                if new_band != band
                else ""
            )
            scr_note = f" ({scr_abs} absorbed by Energy Screen)" if scr_abs > 0 else ""
            summary = (
                f"{actor} unleashes {prop_name} ({dice_expr}) on {mon_label}: "
                f"{dealt_hull} HP damage{scr_note}.{push_note}"
            )
            if scr_abs > 0:
                floating_chips.append({"target": "enemy", "text": f"SCREEN -{scr_abs}", "tone": "barrier"})
            if dealt_hull > 0:
                floating_chips.append({"target": "enemy", "text": f"-{dealt_hull} HP", "tone": "danger"})
            if defeated:
                floating_chips.append({"target": "enemy", "text": "DEFEATED!", "tone": "gold"})
            if new_band != band:
                floating_chips.append(
                    {"target": "enemy", "text": f"PUSH -> {RANGE_BAND_META[new_band]['short_label'].upper()}", "tone": "warn"}
                )
        else:
            summary = f"{actor} triggers {prop_name}, but no target stands in range."

    elif kind == "cover":
        ac_bonus = 2
        cover_turns = 2
        summary = f"{actor} fortifies behind {prop_name} (+2 Cover AC for 2 rounds)."
        floating_chips = [{"target": "player", "text": "+2 COVER AC (2T)", "tone": "barrier"}]

    elif kind == "blind":
        enemy_hit_penalty = 2
        enemy_blind_turns = 2
        summary = f"{actor} activates {prop_name}: enemies suffer -2 To-Hit for 2 rounds."
        floating_chips = [{"target": "enemy", "text": "BLINDED -2 HIT (2T)", "tone": "warn"}]

    else:
        raise ValueError(f"Unsupported prop kind '{kind}'.")

    return {
        "prop_id": clean_prop_id,
        "prop_name": prop_name,
        "icon": str(prop["icon"]),
        "kind": kind,
        "terrain_key": terrain_key,
        "living_monsters": monsters,
        "affected_monsters": affected_monsters,
        "new_range_band": new_band,
        "ac_bonus": ac_bonus,
        "cover_turns": cover_turns,
        "enemy_hit_penalty": enemy_hit_penalty,
        "enemy_blind_turns": enemy_blind_turns,
        "total_damage": total_damage,
        "hull_damage": hull_damage,
        "screen_absorbed": screen_absorbed,
        "summary": summary,
        "flavor": str(prop["flavor"]),
        "floating_chips": floating_chips,
    }
