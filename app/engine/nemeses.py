"""Pure Python recurring named Wasteland Nemesis rival scavenger crews.

No FastAPI imports. All public functions are deterministic when given an
explicit ``random.Random`` instance and never mutate caller-owned
``CharacterSheet`` instances.
"""

from __future__ import annotations

import copy
import random
from typing import Any

from app.engine.characters import CharacterSheet
from app.engine.inventory_state import MAX_CURRENCY_VALUE

GRUDGE_LABELS: dict[int, str] = {
    0: "Rival",
    1: "Grudge",
    2: "Bitter Grudge",
    3: "Blood Vendetta",
}

NEMESIS_SECTOR_NAMES: dict[str, str] = {
    "sector-7-shattered-spire": "Sector 7: The Shattered Spire",
    "glass-crater-basin": "Glass Crater Basin",
    "bramble-verge": "Bramble Verge",
    "rustbelt-deadlands": "Rustbelt Deadlands",
    "old-metro-floodplain": "Old Metro Floodplain",
    "cinder-ridge-sector": "Cinder Ridge Sector",
    "mech-land-fringe-44": "Mech-Land Fringe 44",
    "starport-omega-deadzone": "Starport Omega Deadzone",
}

HAVEN_ADJACENT_SECTORS: tuple[str, ...] = (
    "sector-7-shattered-spire",
    "bramble-verge",
    "rustbelt-deadlands",
    "mech-land-fringe-44",
)

ALL_SECTOR_IDS: tuple[str, ...] = tuple(NEMESIS_SECTOR_NAMES.keys())

BATTLE_SCAR_POOL: tuple[str, ...] = (
    "Plasma-Charred Pauldron",
    "Cracked Optic Visor",
    "Shattered Knee Actuator",
    "Acid-Etched Jawplate",
    "Arc-Welded Ribcage",
    "Scorched Shoulder Servos",
    "Jagged Cheekplate Scar",
)

NEMESIS_CREW_SPECS: tuple[dict[str, Any], ...] = (
    {
        "nemesis_id": "rust-vultures",
        "leader_name": "Vexra Iron-Tongue",
        "crew_name": "The Rust-Vultures",
        "display_name": "Vexra Iron-Tongue & The Rust-Vultures",
        "epithet": "Scrap-Baron of the Overpass",
        "alliance_id": "the-iron-society",
        "emblem_url": "/assets/images/alliances/the-iron-society.webp",
        "portrait_url": "/assets/images/creatures/badder.png",
        "starting_sectors": ("rustbelt-deadlands", "sector-7-shattered-spire"),
        "base_bounty": 180,
        "base_ac": 4,
        "base_hp": 34,
        "base_hd": 6,
        "movement": "12m/turn",
        "mental_strength": 11,
        "energy_screen_hp": 0,
        "primary_attack": {
            "name": "Scrap-Cleaver",
            "damage_dice": "1d8+2",
            "attack_type": "melee",
            "flavor_kind": "slash",
            "special_note": "Serrated duralloy edge hammered from highway girders.",
        },
        "secondary_attack": {
            "name": "Sawtooth Crossbow",
            "damage_dice": "1d6+1",
            "attack_type": "ranged",
            "flavor_kind": "arrow",
            "special_note": "Rusted salvage bolts tipped with scrap-barbs.",
        },
        "special_ability": (
            "Vulture Pack Feint",
            "Coordinates flanking scrap-gunners across ruined sightlines to keep high-value salvage boxed in.",
        ),
        "description": (
            "Notorious Iron Society salvage raiders who strip fallen scouts clean along the broken duralloy overpasses."
        ),
    },
    {
        "nemesis_id": "pale-scalpel",
        "leader_name": "Brother Kaelen",
        "crew_name": "The Pale Scalpel",
        "display_name": "Brother Kaelen & The Pale Scalpel",
        "epithet": "Zealot Chirurgeon of Purity",
        "alliance_id": "knights-of-genetic-purity",
        "emblem_url": "/assets/images/alliances/knights-of-genetic-purity.webp",
        "portrait_url": "/assets/images/creatures/ark.png",
        "starting_sectors": ("bramble-verge", "glass-crater-basin"),
        "base_bounty": 220,
        "base_ac": 4,
        "base_hp": 38,
        "base_hd": 7,
        "movement": "12m/turn",
        "mental_strength": 13,
        "energy_screen_hp": 0,
        "primary_attack": {
            "name": "Surgical Vibro-Lance",
            "damage_dice": "1d10+1",
            "attack_type": "melee",
            "flavor_kind": "pierce",
            "special_note": "Pre-Cataclysm steel tipped with high-frequency blade hum.",
        },
        "secondary_attack": {
            "name": "Purifier Needle Dart",
            "damage_dice": "1d6",
            "attack_type": "ranged",
            "flavor_kind": "dart",
            "poison_intensity": 8,
            "special_note": "Sterilizing toxin vial drawn from stolen bunker clinics.",
        },
        "special_ability": (
            "Clinic-Grade Triage",
            "Deploys cold antiseptic smoke and field stitches to slip clear when cornered.",
        ),
        "description": (
            "A splinter cell of Knights of Genetic Purity zealots hunting mutated relic-bearers across green and glass alike."
        ),
    },
    {
        "nemesis_id": "scrap-choir",
        "leader_name": "Unit Null-9",
        "crew_name": "The Scrap Choir",
        "display_name": "Unit Null-9 & The Scrap Choir",
        "epithet": "Cantor of the Broken Relay",
        "alliance_id": "the-created",
        "emblem_url": "/assets/images/alliances/the-created.webp",
        "portrait_url": "/assets/images/creatures/android-warrior.png",
        "starting_sectors": ("mech-land-fringe-44", "old-metro-floodplain"),
        "base_bounty": 260,
        "base_ac": 3,
        "base_hp": 44,
        "base_hd": 8,
        "movement": "15m/turn",
        "mental_strength": 16,
        "energy_screen_hp": 12,
        "primary_attack": {
            "name": "Arc-Baton Overload",
            "damage_dice": "1d10+2",
            "attack_type": "melee",
            "flavor_kind": "shock",
            "special_note": "Sings with harmonic relay discharge on contact.",
        },
        "secondary_attack": {
            "name": "Choir Laser Pulse",
            "damage_dice": "2d6",
            "attack_type": "ranged",
            "flavor_kind": "laser",
            "special_note": "Synchronized targeting beam relayed from rogue drones.",
        },
        "special_ability": (
            "Relay-Linked Energy Screen",
            "Projects a salvaged 12 HP energy screen boosted by the Scrap Choir's drone chorus.",
        ),
        "description": (
            "An awakened autonomous android directing a choir of salvaged war-servos that harvest Ancient relay cores."
        ),
    },
)

NEMESIS_SPEC_BY_ID: dict[str, dict[str, Any]] = {
    spec["nemesis_id"]: spec for spec in NEMESIS_CREW_SPECS
}

_SCAR_TAUNT_SNIPPETS: dict[str, str] = {
    "Plasma-Charred Pauldron": "This slag-burnt plate still remembers your scent.",
    "Cracked Optic Visor": "Half-blind behind cracked glass, I still track every bootprint you leave.",
    "Shattered Knee Actuator": "The hinge clicks louder now — and every step sounds like your funeral.",
    "Acid-Etched Jawplate": "Acid took the enamel off my smile, not my appetite for payback.",
    "Arc-Welded Ribcage": "Welded back together with scrap wire just to settle our ledger.",
    "Scorched Shoulder Servos": "My servos whine every dawn reminding me who owes me a chassis.",
    "Jagged Cheekplate Scar": "Keep staring at the groove on my cheek — you paid for the next round.",
}


def get_grudge_label(grudge_level: int) -> str:
    """Return canonical grudge label for levels 0..3."""
    clamped = max(0, min(3, int(grudge_level or 0)))
    return GRUDGE_LABELS[clamped]


def build_nemesis_taunt(nemesis: dict[str, Any]) -> str:
    """Generate a vivid dynamic taunt line reflecting grudge level, scars, and status."""
    nid = str(nemesis.get("nemesis_id") or "").strip().lower()
    status = str(nemesis.get("status") or "roaming").strip().lower()
    grudge = max(0, min(3, int(nemesis.get("grudge_level") or 0)))
    scars = [str(s) for s in (nemesis.get("scars") or []) if str(s).strip()]
    bounty = int(nemesis.get("bounty_domars") or 0)

    if status == "defeated":
        defeated_day = nemesis.get("defeated_day")
        day_note = f" on Day {defeated_day}" if defeated_day else ""
        return f"Contract closed{day_note}. The frontier speaks quietly of their downfall."

    scar_line = ""
    if scars:
        latest_scar = scars[-1]
        scar_line = " " + _SCAR_TAUNT_SNIPPETS.get(
            latest_scar, f"This {latest_scar.lower()} keeps your debt fresh."
        )

    if nid == "rust-vultures":
        base_lines = {
            0: "Pretty gear for a softfoot. Leave the cells on the highway and nobody bleeds.",
            1: "Heard you were strutting past Broken Spindle with my salvage! Drop it or lose it.",
            2: f"Price on my head climbed to {bounty} Domars? Fine — I'll peel yours right off first!",
            3: "No more warnings, no more tolls. My Vultures smell blood on the overpass!",
        }
    elif nid == "pale-scalpel":
        base_lines = {
            0: "Step away from the Vault door. Unclean hands taint what the Ancients preserved.",
            1: "The Scalpel does not forget an interrupted purge. Kneel and be weighed.",
            2: f"A {bounty}-Domar price buys only sharper steel, apostate. Our incision awaits.",
            3: "By ash and scalpel, your lineage ends before the next watch rolls over!",
        }
    else:
        base_lines = {
            0: "SIGNAL DETECTED. Surrender relay salvage and your biological chassis may exit.",
            1: "HOSTILITY INDEX ELEVATED. Previous engagement data integrated into Choir targeting.",
            2: f"BOUNTY QUERY: {bounty} DOMARS. Choir harmony recalibrated for lethal termination.",
            3: "BLOOD VENDETTA PROTOCOL: Unit Null-9 locks onto your pulse. Resistance is static.",
        }
    return base_lines[grudge] + scar_line


def _make_nemesis_entry(
    spec: dict[str, Any],
    sector_id: str,
) -> dict[str, Any]:
    clean_sector = sector_id if sector_id in NEMESIS_SECTOR_NAMES else "sector-7-shattered-spire"
    entry: dict[str, Any] = {
        "nemesis_id": spec["nemesis_id"],
        "leader_name": spec["leader_name"],
        "crew_name": spec["crew_name"],
        "display_name": spec["display_name"],
        "epithet": spec["epithet"],
        "alliance_id": spec["alliance_id"],
        "emblem_url": spec["emblem_url"],
        "portrait_url": spec["portrait_url"],
        "current_sector_id": clean_sector,
        "current_sector_name": NEMESIS_SECTOR_NAMES[clean_sector],
        "status": "roaming",
        "grudge_level": 0,
        "grudge_label": GRUDGE_LABELS[0],
        "scars": [],
        "bounty_domars": int(spec["base_bounty"]),
        "clashes_count": 0,
        "taunt_line": "",
        "defeated_day": None,
    }
    entry["taunt_line"] = build_nemesis_taunt(entry)
    return entry


def build_initial_nemeses(
    seed_int: int,
    *,
    preset_id: str | None = None,
) -> list[dict[str, Any]]:
    """Deterministically seed the 3 recurring named rival scavenger crews for a campaign."""
    preset_bias = sum(ord(ch) for ch in str(preset_id or ""))
    rng = random.Random((abs(int(seed_int)) ^ 0x5E7E5151 ^ preset_bias) & 0x7FFFFFFF)
    used_sectors: set[str] = set()
    entries: list[dict[str, Any]] = []
    for spec in NEMESIS_CREW_SPECS:
        candidates = [s for s in spec["starting_sectors"] if s not in used_sectors]
        if not candidates:
            candidates = [s for s in ALL_SECTOR_IDS if s not in used_sectors]
        chosen_sector = rng.choice(candidates)
        used_sectors.add(chosen_sector)
        entries.append(_make_nemesis_entry(spec, chosen_sector))
    return entries


def _normalize_nemesis_entry(
    raw: dict[str, Any],
    spec: dict[str, Any],
) -> dict[str, Any]:
    raw_sector = str(raw.get("current_sector_id") or spec["starting_sectors"][0]).strip().lower()
    sector_id = raw_sector if raw_sector in NEMESIS_SECTOR_NAMES else spec["starting_sectors"][0]
    raw_status = str(raw.get("status") or "roaming").strip().lower()
    status = raw_status if raw_status in ("roaming", "scarred", "vendetta", "defeated") else "roaming"
    try:
        grudge = max(0, min(3, int(raw.get("grudge_level") or 0)))
    except (TypeError, ValueError):
        grudge = 0
    raw_scars = raw.get("scars") if isinstance(raw.get("scars"), list) else []
    scars = [str(s).strip() for s in raw_scars if str(s).strip()][:10]
    try:
        bounty = max(int(spec["base_bounty"]), int(raw.get("bounty_domars") or spec["base_bounty"]))
    except (TypeError, ValueError):
        bounty = int(spec["base_bounty"])
    try:
        clashes = max(0, int(raw.get("clashes_count") or 0))
    except (TypeError, ValueError):
        clashes = 0
    defeated_day = raw.get("defeated_day")
    if defeated_day is not None:
        try:
            defeated_day = max(1, int(defeated_day))
        except (TypeError, ValueError):
            defeated_day = None

    normalized: dict[str, Any] = {
        "nemesis_id": spec["nemesis_id"],
        "leader_name": spec["leader_name"],
        "crew_name": spec["crew_name"],
        "display_name": spec["display_name"],
        "epithet": spec["epithet"],
        "alliance_id": spec["alliance_id"],
        "emblem_url": spec["emblem_url"],
        "portrait_url": spec["portrait_url"],
        "current_sector_id": sector_id,
        "current_sector_name": NEMESIS_SECTOR_NAMES[sector_id],
        "status": status,
        "grudge_level": grudge,
        "grudge_label": get_grudge_label(grudge),
        "scars": scars,
        "bounty_domars": bounty,
        "clashes_count": clashes,
        "taunt_line": "",
        "defeated_day": defeated_day,
    }
    normalized["taunt_line"] = str(raw.get("taunt_line") or "").strip() or build_nemesis_taunt(normalized)
    return normalized


def ensure_campaign_nemeses(
    campaign: dict[str, Any],
    rng: random.Random | None = None,
) -> list[dict[str, Any]]:
    """Lazily backfill and normalize ``campaign['nemeses']`` for new or legacy campaign saves."""
    del rng  # Deterministic seeding uses campaign seed_int so reads never drift.
    raw_seed = campaign.get("seed_int")
    try:
        seed_int = int(raw_seed) if raw_seed is not None else 1978
    except (TypeError, ValueError):
        seed_int = 1978
    preset_id = str(campaign.get("preset_id") or "")
    defaults = build_initial_nemeses(seed_int, preset_id=preset_id)
    default_by_id = {n["nemesis_id"]: n for n in defaults}

    existing_raw = campaign.get("nemeses")
    existing_map: dict[str, dict[str, Any]] = {}
    if isinstance(existing_raw, list):
        for item in existing_raw:
            if isinstance(item, dict) and str(item.get("nemesis_id") or "").strip().lower() in NEMESIS_SPEC_BY_ID:
                existing_map[str(item["nemesis_id"]).strip().lower()] = item

    merged: list[dict[str, Any]] = []
    for spec in NEMESIS_CREW_SPECS:
        nid = spec["nemesis_id"]
        if nid in existing_map:
            merged.append(_normalize_nemesis_entry(existing_map[nid], spec))
        else:
            merged.append(default_by_id[nid])
    campaign["nemeses"] = merged
    return merged


def get_campaign_nemeses_view(character: CharacterSheet | None) -> list[dict[str, Any]]:
    """Return enriched nemesis crew views (empty list outside an active campaign)."""
    from app.engine.solo_campaign import get_active_campaign

    campaign = get_active_campaign(character)
    if campaign is None:
        return []
    nemeses = ensure_campaign_nemeses(campaign)
    return copy.deepcopy(nemeses)


def get_nemesis_in_sector(
    character: CharacterSheet | None,
    sector_id: str,
) -> dict[str, Any] | None:
    """Return the first active (non-defeated) Nemesis patrolling ``sector_id``, if any."""
    clean_sector = str(sector_id or "").strip().lower()
    if not clean_sector:
        return None
    for nem in get_campaign_nemeses_view(character):
        if nem.get("status") != "defeated" and str(nem.get("current_sector_id") or "").strip().lower() == clean_sector:
            return nem
    return None


def advance_nemeses_after_expedition(
    character: CharacterSheet,
    *,
    last_sector_id: str | None = None,
    rng: random.Random | None = None,
) -> tuple[list[dict[str, Any]], CharacterSheet]:
    """Migrate surviving Nemeses across the 8 frontier sectors after an expedition."""
    from app.engine.solo_campaign import get_active_campaign, has_active_campaign

    if not has_active_campaign(character):
        return [], character.model_copy(deep=True)
    campaign = get_active_campaign(character)
    assert campaign is not None
    nemeses = ensure_campaign_nemeses(campaign)
    generator = rng if rng is not None else random.Random(
        (int(campaign.get("seed_int") or 1978) ^ (int(campaign.get("campaign_day") or 1) * 97)) & 0x7FFFFFFF
    )
    target_sector = str(last_sector_id or "").strip().lower()
    movements: list[dict[str, Any]] = []

    occupied: set[str] = {
        str(n["current_sector_id"]) for n in nemeses if n.get("status") != "defeated"
    }
    for nem in nemeses:
        if nem.get("status") == "defeated":
            continue
        old_sector = str(nem["current_sector_id"])
        grudge = int(nem.get("grudge_level") or 0)
        if grudge >= 1:
            hunt_pool: list[str] = []
            if target_sector in NEMESIS_SECTOR_NAMES and target_sector != old_sector:
                hunt_pool.append(target_sector)
            for adj in HAVEN_ADJACENT_SECTORS:
                if adj != old_sector and adj not in hunt_pool:
                    hunt_pool.append(adj)
            preferred = [s for s in hunt_pool if s not in occupied]
            if preferred and (target_sector in preferred and generator.random() < 0.55):
                new_sector = target_sector
            elif preferred:
                new_sector = generator.choice(preferred)
            else:
                fallback = [s for s in ALL_SECTOR_IDS if s != old_sector]
                new_sector = generator.choice(fallback)
        else:
            candidates = [s for s in ALL_SECTOR_IDS if s != old_sector and s not in occupied]
            if not candidates:
                candidates = [s for s in ALL_SECTOR_IDS if s != old_sector]
            new_sector = generator.choice(candidates)

        if new_sector != old_sector:
            occupied.discard(old_sector)
            occupied.add(new_sector)
            nem["current_sector_id"] = new_sector
            nem["current_sector_name"] = NEMESIS_SECTOR_NAMES[new_sector]
            movements.append(
                {
                    "nemesis_id": nem["nemesis_id"],
                    "display_name": nem["display_name"],
                    "from_sector_id": old_sector,
                    "to_sector_id": new_sector,
                    "to_sector_name": NEMESIS_SECTOR_NAMES[new_sector],
                    "grudge_level": grudge,
                }
            )

    campaign["nemeses"] = nemeses
    campaign["campaign_revision"] = max(1, int(campaign.get("campaign_revision") or 1)) + 1
    updated = character.model_copy(deep=True, update={"solo_campaign": campaign})
    return movements, updated


def _build_nemesis_attack_dict(spec_attack: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": str(spec_attack["name"]),
        "count": 1,
        "damage_dice": str(spec_attack["damage_dice"]),
        "attack_type": str(spec_attack["attack_type"]),
        "flavor_kind": str(spec_attack["flavor_kind"]),
        "poison_intensity": spec_attack.get("poison_intensity"),
        "poison_random": False,
        "poison_paralytic": False,
        "radiation_intensity": None,
        "radiation_random": False,
        "mental_attack_ms": None,
        "special_note": spec_attack.get("special_note"),
    }


def build_nemesis_combat_creature(
    nemesis: dict[str, Any],
    character: CharacterSheet | None = None,
) -> dict[str, Any]:
    """Build a Combat-Arena-compatible ``custom_creature`` dict for a Nemesis crew leader."""
    from app.engine.solo_campaign import get_active_campaign_modifiers

    nid = str(nemesis.get("nemesis_id") or "").strip().lower()
    spec = NEMESIS_SPEC_BY_ID.get(nid)
    if spec is None:
        raise ValueError(f"Unknown nemesis_id {nemesis.get('nemesis_id')!r}.")

    grudge = max(0, min(3, int(nemesis.get("grudge_level") or 0)))
    scars = [str(s) for s in (nemesis.get("scars") or []) if str(s).strip()]
    hp_mult = float(get_active_campaign_modifiers(character)["enemy_hp_mult"]) if character is not None else 1.0

    ac = max(2, int(spec["base_ac"]) - (1 if grudge >= 2 else 0))
    hd = int(spec["base_hd"]) + grudge
    hp = max(18, round((int(spec["base_hp"]) + grudge * 9) * hp_mult))
    screen_base = int(spec["energy_screen_hp"])
    energy_screen_hp = (screen_base + grudge * 4) if screen_base > 0 else 0

    attacks = [
        _build_nemesis_attack_dict(spec["primary_attack"]),
        _build_nemesis_attack_dict(spec["secondary_attack"]),
    ]
    ability_name, ability_desc = spec["special_ability"]
    special_abilities: list[dict[str, str]] = [
        {"name": ability_name, "description": ability_desc},
    ]
    if scars:
        special_abilities.append(
            {
                "name": "Battle-Scarred Veteran",
                "description": (
                    f"Carries earned scar(s): {', '.join(scars)}. "
                    f"Grudge level {grudge} ({get_grudge_label(grudge)}) drives relentless ferocity."
                ),
            }
        )
    if energy_screen_hp > 0:
        special_abilities.append(
            {
                "name": "Energy Screen",
                "description": f"Absorbs up to {energy_screen_hp} HP of incoming damage before hull breach.",
            }
        )

    resistances = [f"Energy Screen ({energy_screen_hp} HP)"] if energy_screen_hp > 0 else []
    immunities = ["mental", "poison"] if nid == "scrap-choir" else []

    return {
        "slug": f"nemesis-{nid}",
        "name": str(nemesis.get("display_name") or spec["display_name"]),
        "base_species": "Rival Scavenger Crew",
        "image": str(nemesis.get("portrait_url") or spec["portrait_url"]),
        "image_url": str(nemesis.get("portrait_url") or spec["portrait_url"]),
        "emblem_url": str(nemesis.get("emblem_url") or spec["emblem_url"]),
        "stats": {
            "armor_class": str(ac),
            "movement": str(spec["movement"]),
            "hit_dice": f"{hp} Hit Points",
            "hit_points": hp,
            "number_appearing": "1",
        },
        "special_abilities": special_abilities,
        "description": f"{spec['description']} {build_nemesis_taunt(nemesis)}",
        "combat_profile": {
            "armor_class": ac,
            "hit_dice": hd,
            "mental_strength": int(spec["mental_strength"]) + grudge,
            "morale": min(12, 9 + grudge),
            "attack_mode": "choose",
            "attacks": attacks,
            "immunities": immunities,
            "resistances": resistances,
            "special_tactics": (
                f"{get_grudge_label(grudge)} Nemesis encounter (Bounty {int(nemesis.get('bounty_domars') or spec['base_bounty'])} Domars)."
            ),
        },
        "is_custom": True,
        "is_nemesis": True,
        "nemesis_id": nid,
        "grudge_level": grudge,
        "grudge_label": get_grudge_label(grudge),
        "bounty_domars": int(nemesis.get("bounty_domars") or spec["base_bounty"]),
        "scars": scars,
        "energy_screen_hp": energy_screen_hp,
    }


def _safe_add_domars(current: int, amount: int) -> tuple[int, int]:
    actual = min(max(0, int(amount)), max(0, MAX_CURRENCY_VALUE - int(current)))
    return int(current) + actual, actual


def resolve_nemesis_clash_outcome(
    character: CharacterSheet,
    nemesis_id: str,
    *,
    outcome: str,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Resolve a Nemesis victory, parley, flee, or defeat (pure, non-mutating)."""
    from app.engine.experience import award_experience
    from app.engine.solo_campaign import (
        CampaignConflictError,
        _append_world_event,
        _prepend_campaign_journal,
        get_active_campaign,
        get_active_campaign_modifiers,
        has_active_campaign,
    )

    if not has_active_campaign(character):
        raise CampaignConflictError("An active solo campaign is required to resolve a Nemesis clash.")
    campaign = get_active_campaign(character)
    assert campaign is not None
    nemeses = ensure_campaign_nemeses(campaign)

    clean_id = str(nemesis_id or "").strip().lower()
    target = next((n for n in nemeses if n["nemesis_id"] == clean_id), None)
    if target is None:
        raise ValueError(f"Unknown nemesis_id {nemesis_id!r}.")
    if target.get("status") == "defeated":
        raise ValueError(f"{target['display_name']} has already been defeated.")

    clean_outcome = str(outcome or "").strip().lower()
    if clean_outcome not in ("victory", "parley", "fled", "defeat"):
        raise ValueError(f"Unsupported nemesis outcome {outcome!r}.")

    generator = rng if rng is not None else random.Random(
        (int(campaign.get("seed_int") or 1978) ^ (int(target["clashes_count"]) + 1) * 131) & 0x7FFFFFFF
    )
    camp_mods = get_active_campaign_modifiers(character)
    xp_mult = float(camp_mods["xp_mult"])
    domars_mult = float(camp_mods["domars_mult"])
    working = character.model_copy(deep=True)
    explorer_name = working.name or "Explorer"

    domars_awarded = 0
    xp_awarded = 0
    titles_unlocked: list[str] = []
    scar_earned: str | None = None
    revealed_poi = False
    nemesis_defeated = False
    result_outcome = clean_outcome
    headline = ""
    summary = ""
    event_tag = "NEMESIS CLASH"
    journal_flavor = ""
    old_sector_id = str(target["current_sector_id"])

    if clean_outcome == "victory":
        first_clash = (
            int(target.get("clashes_count") or 0) == 0
            and str(target.get("status") or "roaming") not in ("scarred", "vendetta")
        )
        if first_clash:
            unused_scars = [s for s in BATTLE_SCAR_POOL if s not in target["scars"]]
            scar_earned = generator.choice(unused_scars or list(BATTLE_SCAR_POOL))
            target["scars"].append(scar_earned)
            target["clashes_count"] = int(target.get("clashes_count") or 0) + 1
            target["grudge_level"] = min(3, int(target.get("grudge_level") or 0) + 1)
            target["grudge_label"] = get_grudge_label(target["grudge_level"])
            target["bounty_domars"] = int(target["bounty_domars"]) + 60
            target["status"] = "scarred"

            other_sectors = [s for s in ALL_SECTOR_IDS if s != old_sector_id]
            new_sector = generator.choice(other_sectors)
            target["current_sector_id"] = new_sector
            target["current_sector_name"] = NEMESIS_SECTOR_NAMES[new_sector]
            target["taunt_line"] = build_nemesis_taunt(target)

            new_domars, domars_awarded = _safe_add_domars(working.domars, round(75 * domars_mult))
            working = working.model_copy(update={"domars": new_domars})
            xp_res, working = award_experience(
                working,
                round(150 * xp_mult),
                reason=f"Scarred rival nemesis {target['display_name']}",
            )
            xp_awarded = int(xp_res["xp_awarded"])

            result_outcome = "escaped_scarred"
            event_tag = "NEMESIS SCARRED"
            headline = f"{target['leader_name']} Escapes Scarred!"
            summary = (
                f"{target['display_name']} broke contact bearing a {scar_earned}! "
                f"Grudge -> {target['grudge_label']} ({target['grudge_level']}/3), "
                f"Bounty raised to {target['bounty_domars']} Domars (+60D), relocated to {target['current_sector_name']}. "
                f"Immediate salvage: +{domars_awarded} Domars, +{xp_awarded} XP."
            )
            journal_flavor = (
                f"Smoke curls across the wreck as {explorer_name} drives {target['display_name']} back into the dust. "
                f"They flee clutching a fresh {scar_earned}, swearing vengeance from {target['current_sector_name']}."
            )
        else:
            bounty_raw = round(int(target["bounty_domars"]) * domars_mult)
            new_domars, domars_awarded = _safe_add_domars(working.domars, bounty_raw)
            working = working.model_copy(update={"domars": new_domars})
            xp_res, working = award_experience(
                working,
                round(300 * xp_mult),
                reason=f"Collected bounty on {target['display_name']}",
            )
            xp_awarded = int(xp_res["xp_awarded"])

            target["clashes_count"] = int(target.get("clashes_count") or 0) + 1
            target["status"] = "defeated"
            target["defeated_day"] = int(campaign.get("campaign_day") or 1)
            target["taunt_line"] = build_nemesis_taunt(target)
            nemesis_defeated = True

            titles = list(working.explorer_titles or [])
            if "Wasteland Bounty Hunter" not in titles:
                titles.append("Wasteland Bounty Hunter")
                titles_unlocked.append("Wasteland Bounty Hunter")
            all_defeated = all(n.get("status") == "defeated" for n in nemeses)
            if all_defeated and "Nemesis Breaker" not in titles:
                titles.append("Nemesis Breaker")
                titles_unlocked.append("Nemesis Breaker")
            working = working.model_copy(update={"explorer_titles": titles})

            result_outcome = "defeated"
            event_tag = "BOUNTY CLAIMED"
            headline = f"Bounty Closed: {target['display_name']}!"
            title_note = f" Unlocked title(s): {', '.join(titles_unlocked)}." if titles_unlocked else ""
            summary = (
                f"Decisive victory over {target['display_name']}! "
                f"Paid full bounty +{domars_awarded} Domars and +{xp_awarded} XP.{title_note}"
            )
            journal_flavor = (
                f"The rival crew's banner falls for good as {explorer_name} ends {target['display_name']}'s "
                f"reign across {target['current_sector_name']} and claims the Haven bounty ledger."
            )

    elif clean_outcome == "parley":
        target["clashes_count"] = int(target.get("clashes_count") or 0) + 1
        target["grudge_level"] = max(0, int(target.get("grudge_level") or 0) - 1)
        target["grudge_label"] = get_grudge_label(target["grudge_level"])
        if target["status"] == "vendetta" and target["grudge_level"] < 3:
            target["status"] = "scarred" if target["scars"] else "roaming"
        target["taunt_line"] = build_nemesis_taunt(target)
        revealed_poi = True

        result_outcome = "parley"
        event_tag = "NEMESIS PARLEY"
        headline = f"Truce Brokered with {target['crew_name']}"
        summary = (
            f"Cooled grudge with {target['display_name']} -> {target['grudge_label']} ({target['grudge_level']}/3) "
            "and traded bearings for an unrevealed sector POI."
        )
        journal_flavor = (
            f"Hands hover over triggers, yet {explorer_name} talks {target['leader_name']} down long enough "
            "to swap frontier coordinates and cool old blood."
        )

    else:  # fled or defeat
        target["clashes_count"] = int(target.get("clashes_count") or 0) + 1
        target["grudge_level"] = min(3, int(target.get("grudge_level") or 0) + 1)
        target["grudge_label"] = get_grudge_label(target["grudge_level"])
        if target["grudge_level"] >= 3:
            target["status"] = "vendetta"
        target["bounty_domars"] = int(target["bounty_domars"]) + 40
        target["taunt_line"] = build_nemesis_taunt(target)

        result_outcome = clean_outcome
        event_tag = "NEMESIS ESCALATION"
        headline = f"{target['leader_name']} Mocks Your Retreat!"
        summary = (
            f"{target['display_name']} jeers at your retreat! "
            f"Grudge -> {target['grudge_label']} ({target['grudge_level']}/3), "
            f"Bounty raised to {target['bounty_domars']} Domars (+40D)."
        )
        journal_flavor = (
            f"Laughter and static crackle behind {explorer_name} as {target['display_name']} marks another "
            "tally against Broken Spindle's boldest scout."
        )

    campaign["nemeses"] = nemeses
    campaign["campaign_revision"] = max(1, int(campaign.get("campaign_revision") or 1)) + 1
    _append_world_event(
        campaign,
        tag=event_tag,
        headline=headline,
        detail=summary,
        sector_id=str(target["current_sector_id"]),
    )
    updated_journal = _prepend_campaign_journal(
        working,
        day=int(campaign.get("campaign_day") or 1),
        event_type="nemesis",
        title=headline,
        flavor=journal_flavor,
        mechanics=summary,
    )
    updated_char = working.model_copy(
        deep=True,
        update={
            "solo_campaign": campaign,
            "campaign_journal": updated_journal,
        },
    )
    return (
        {
            "outcome": result_outcome,
            "nemesis_id": target["nemesis_id"],
            "display_name": target["display_name"],
            "nemesis_defeated": nemesis_defeated,
            "all_defeated": all(n.get("status") == "defeated" for n in nemeses),
            "scar_earned": scar_earned,
            "new_grudge_level": int(target["grudge_level"]),
            "new_grudge_label": target["grudge_label"],
            "bounty_domars": int(target["bounty_domars"]),
            "new_sector_id": target["current_sector_id"],
            "new_sector_name": target["current_sector_name"],
            "revealed_poi": revealed_poi,
            "domars_awarded": domars_awarded,
            "xp_awarded": xp_awarded,
            "titles_unlocked": titles_unlocked,
            "summary": summary,
            "headline": headline,
            "nemesis": copy.deepcopy(target),
        },
        updated_char,
    )
