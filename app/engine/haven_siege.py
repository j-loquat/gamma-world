"""Pure Python 4-phase playable Haven Defense Sieges ("The Red Siren").

No FastAPI imports. All public functions are deterministic when given an
explicit ``random.Random`` instance and never mutate caller-owned
``CharacterSheet`` instances.
"""

from __future__ import annotations

import copy
import random
import uuid
from typing import Any

from app.engine.campaign_presets import ALL_ALLIANCE_DISPLAY_NAMES
from app.engine.characters import CharacterSheet, default_campaign_stats
from app.engine.data_store import GameData
from app.engine.dice import roll_dice
from app.engine.experience import award_experience
from app.engine.inventory_state import MAX_CURRENCY_VALUE, is_explorer_at_haven
from app.engine.nemeses import (
    build_nemesis_combat_creature,
    get_campaign_nemeses_view,
)
from app.engine.solo_campaign import (
    CampaignConflictError,
    _append_world_event,
    _clock_status_for_segments,
    _prepend_campaign_journal,
    get_active_campaign,
    get_active_campaign_modifiers,
    get_faction_clocks_view,
    get_haven_upgrade_ranks,
    has_active_campaign,
    resolve_alliance_emblem_url,
)
from app.engine.vault_delve import _roll_vault_artifact, _store_cloaked_relic
from app.engine.vehicles import get_active_vehicle
from app.engine.workshop import get_active_companion_robot

SORTIE_MIN_SEGMENTS = 4
TRUCE_COST_DOMARS = 65
BREACH_MAX_TRIBUTE_DOMARS = 80

SIEGE_PHASE_IMAGES: tuple[str, ...] = (
    "/assets/images/scenes/facility-watchtower.webp",
    "/assets/images/scenes/facility-robot-bay.webp",
    "/assets/images/scenes/facility-archive-hearth.webp",
    "/assets/images/scenes/haven-tier-2-beacon.webp",
)
BASTION_PHASE_4_IMAGE = "/assets/images/scenes/haven-tier-3-bastion.webp"

_VANGUARD_SPECS: dict[str, dict[str, Any]] = {
    "the-iron-society": {
        "name": "Iron-Boss Grask",
        "title": "Siege-Ram Captain",
        "portrait_url": "/assets/images/creatures/badder.png",
        "ac": 4,
        "hp": 36,
        "hd": 6,
        "attack_name": "Duralloy Breach-Maul",
        "damage_dice": "1d10+1",
        "energy_screen_hp": 0,
    },
    "knights-of-genetic-purity": {
        "name": "Purifier Vane",
        "title": "Crusade Lancer Commander",
        "portrait_url": "/assets/images/creatures/ark.png",
        "ac": 4,
        "hp": 38,
        "hd": 7,
        "attack_name": "Chrome Shock-Lance",
        "damage_dice": "1d10+1",
        "energy_screen_hp": 0,
    },
    "the-created": {
        "name": "Warden Prime-7",
        "title": "Synthetic Breacher Unit",
        "portrait_url": "/assets/images/creatures/android-warrior.png",
        "ac": 3,
        "hp": 46,
        "hd": 8,
        "attack_name": "High-Volt Ram Claw",
        "damage_dice": "2d6",
        "energy_screen_hp": 12,
    },
    "restorationists": {
        "name": "Field-Marshal Dren",
        "title": "Salvage Reclamation Lead",
        "portrait_url": "/assets/images/creatures/android-thinker.png",
        "ac": 4,
        "hp": 36,
        "hd": 6,
        "attack_name": "Salvaged Stun-Carbine",
        "damage_dice": "1d8+2",
        "energy_screen_hp": 8,
    },
    "the-archivists": {
        "name": "Collector Nyra",
        "title": "Lockbox Raider Lead",
        "portrait_url": "/assets/images/creatures/sleeth.png",
        "ac": 5,
        "hp": 34,
        "hd": 6,
        "attack_name": "Disruptor Baton",
        "damage_dice": "1d8+1",
        "energy_screen_hp": 0,
    },
    "the-followers-of-the-voice": {
        "name": "Cantor Hesh",
        "title": "Relay-Bound Enforcer",
        "portrait_url": "/assets/images/creatures/hoop.png",
        "ac": 5,
        "hp": 34,
        "hd": 6,
        "attack_name": "Resonance Staff",
        "damage_dice": "1d8+1",
        "energy_screen_hp": 0,
    },
    "friends-of-entropy": {
        "name": "Red-Shroud Syla",
        "title": "Ash-Pack Fanatic",
        "portrait_url": "/assets/images/creatures/hisser.png",
        "ac": 3,
        "hp": 40,
        "hd": 7,
        "attack_name": "Cinder-Venom Fangblade",
        "damage_dice": "1d8+2",
        "energy_screen_hp": 0,
    },
    "seekers": {
        "name": "Hammer-Bearer Tor",
        "title": "Tech-Purge Zealot",
        "portrait_url": "/assets/images/creatures/brutorz.png",
        "ac": 4,
        "hp": 38,
        "hd": 7,
        "attack_name": "Anvil Sledge",
        "damage_dice": "1d10+2",
        "energy_screen_hp": 0,
    },
    "zoopremisists": {
        "name": "Pack-Speaker Ryn",
        "title": "Wild-Claw Vanguard",
        "portrait_url": "/assets/images/creatures/barl-nep.png",
        "ac": 5,
        "hp": 36,
        "hd": 6,
        "attack_name": "Rending Claw Gauntlet",
        "damage_dice": "1d8+2",
        "energy_screen_hp": 0,
    },
    "the-radioactivists": {
        "name": "Glow-Herald Zek",
        "title": "Isotope Torchbearer",
        "portrait_url": "/assets/images/creatures/zarn.png",
        "ac": 5,
        "hp": 34,
        "hd": 6,
        "attack_name": "Slag-Glass Flail",
        "damage_dice": "1d8+1",
        "energy_screen_hp": 0,
    },
    "the-ranks-of-the-fit": {
        "name": "Tribune Vark",
        "title": "Domination Raider",
        "portrait_url": "/assets/images/creatures/menarl.png",
        "ac": 4,
        "hp": 38,
        "hd": 7,
        "attack_name": "Heavy Pike",
        "damage_dice": "1d10+1",
        "energy_screen_hp": 0,
    },
    "healers": {
        "name": "Steward Pell",
        "title": "Embargo Bailiff",
        "portrait_url": "/assets/images/creatures/cal-then.png",
        "ac": 6,
        "hp": 30,
        "hd": 5,
        "attack_name": "Mercy Baton",
        "damage_dice": "1d8",
        "energy_screen_hp": 0,
    },
    "brotherhood-of-thought": {
        "name": "Sentinel Orin",
        "title": "Psi-Shield Captain",
        "portrait_url": "/assets/images/creatures/seroon-lou.png",
        "ac": 5,
        "hp": 34,
        "hd": 6,
        "attack_name": "Mind-Edge Sabre",
        "damage_dice": "1d8+1",
        "energy_screen_hp": 0,
    },
}


def _attr_mod(val: int) -> int:
    return max(-2, min(3, (max(3, min(18, int(val))) - 10) // 2))


def _safe_add_domars(current: int, amount: int) -> tuple[int, int]:
    actual = min(max(0, int(amount)), max(0, MAX_CURRENCY_VALUE - int(current)))
    return int(current) + actual, actual


def _bump_sieges_won_stat(character: CharacterSheet) -> dict[str, int]:
    stats = default_campaign_stats()
    if isinstance(character.campaign_stats, dict):
        for k, v in character.campaign_stats.items():
            if isinstance(v, int):
                stats[k] = v
    stats["sieges_won"] = max(0, int(stats.get("sieges_won", 0)) + 1)
    return stats


def _living_companion(character: CharacterSheet) -> dict[str, Any] | None:
    robot = get_active_companion_robot(character)
    if robot is None:
        return None
    hp = int(robot.get("current_hp") or robot.get("hp") or 0)
    if hp <= 0 or bool(robot.get("destroyed")):
        return None
    return robot


def _operational_ram_vehicle(character: CharacterSheet) -> dict[str, Any] | None:
    vehicle = get_active_vehicle(character)
    if not isinstance(vehicle, dict):
        return None
    if str(vehicle.get("status") or "operational").strip().lower() != "operational":
        return None
    if int(vehicle.get("shield_hp") or 0) < 6:
        return None
    return vehicle


def _signature_mutation_name(character: CharacterSheet) -> str | None:
    for mut in (*character.physical_mutations, *character.mental_mutations):
        if not mut.is_defect and mut.name.strip():
            return mut.name.strip()
    return None


def _build_haven_defenses_summary(character: CharacterSheet) -> dict[str, Any]:
    ranks = get_haven_upgrade_ranks(character)
    campaign = get_active_campaign(character)
    prosperity = (
        campaign["haven_prosperity"]
        if campaign is not None
        else {"tier": 0, "label": "Frontier Camp", "total_ranks": 0}
    )
    tier = int(prosperity.get("tier") or 0)
    companion = _living_companion(character)
    ram_vehicle = _operational_ram_vehicle(character)
    sig_mut = _signature_mutation_name(character)

    return {
        "prosperity_tier": tier,
        "prosperity_label": str(prosperity.get("label") or "Frontier Camp"),
        "max_gate_integrity": 10 + 2 * tier,
        "watchtower": {
            "rank": ranks["watchtower"],
            "enabled": ranks["watchtower"] >= 1,
            "auto_pass": ranks["watchtower"] >= 2,
            "summary": (
                "Auto-pass Watchtower Volley (Phase 1)."
                if ranks["watchtower"] >= 2
                else ("+3 DX/IN Watchtower Volley (Phase 1)." if ranks["watchtower"] >= 1 else "Not built.")
            ),
        },
        "robot_bay": {
            "rank": ranks["robot_bay"],
            "enabled": ranks["robot_bay"] >= 1,
            "auto_pass": ranks["robot_bay"] >= 2,
            "summary": (
                "Auto-pass Cog's Perimeter Auto-Turret (Phase 2)."
                if ranks["robot_bay"] >= 2
                else ("+3 Perimeter Auto-Turret check (Phase 2)." if ranks["robot_bay"] >= 1 else "Not built.")
            ),
        },
        "archive_hearth": {
            "rank": ranks["archive_hearth"],
            "enabled": ranks["archive_hearth"] >= 1,
            "auto_pass": ranks["archive_hearth"] >= 2,
            "summary": (
                "Auto-pass Jam Raider Comms (Phase 3)."
                if ranks["archive_hearth"] >= 2
                else ("+3 IN Jam Raider Comms (Phase 3)." if ranks["archive_hearth"] >= 1 else "Not built.")
            ),
        },
        "med_bay": {
            "rank": ranks["med_bay"],
            "enabled": ranks["med_bay"] >= 1,
            "summary": (
                "Doc Vex's Triage Rally: +2 Gate Integrity & +1d6 HP (Phase 3)."
                if ranks["med_bay"] >= 1
                else "Not built."
            ),
        },
        "solar_bench": {
            "rank": ranks["solar_bench"],
            "enabled": ranks["solar_bench"] >= 1,
            "summary": (
                "+3 Overcharge Perimeter Arc-Fences (Phase 3)."
                if ranks["solar_bench"] >= 1
                else "Not built."
            ),
        },
        "companion_robot": (
            {
                "name": str(companion.get("name") or "Companion Robot"),
                "bonus": 3,
                "summary": f"{companion.get('name', 'Companion Robot')} flanking intercept (+3, Phase 2).",
            }
            if companion is not None
            else None
        ),
        "motor_pool_rig": (
            {
                "name": str(ram_vehicle.get("name") or "Motor Pool Rig"),
                "shield_hp": int(ram_vehicle.get("shield_hp") or 0),
                "bonus": 3,
                "summary": f"{ram_vehicle.get('name', 'Rig')} ram/shield intercept (+3, Phase 1).",
            }
            if ram_vehicle is not None
            else None
        ),
        "signature_mutation": sig_mut,
    }


def get_haven_siege_status(character: CharacterSheet | None) -> dict[str, Any]:
    """Return Red Siren status, eligible threat clocks, active siege state, and Haven defenses."""
    if not has_active_campaign(character) or character is None:
        return {
            "has_active_campaign": False,
            "at_haven": is_explorer_at_haven(character) if character is not None else False,
            "red_siren_active": False,
            "urgent_clocks": [],
            "sortie_eligible_clocks": [],
            "threat_clocks": [],
            "active_siege": None,
            "haven_defenses": _build_haven_defenses_summary(character) if character is not None else {},
            "sieges_won": 0,
            "can_launch_siege": False,
        }

    campaign = get_active_campaign(character)
    assert campaign is not None
    at_haven = is_explorer_at_haven(character)
    clocks = get_faction_clocks_view(character)

    urgent_clocks: list[dict[str, Any]] = []
    sortie_eligible_clocks: list[dict[str, Any]] = []
    for c in clocks:
        if c.get("alignment") not in ("hostile", "ambitious"):
            continue
        seg = int(c.get("segments") or 0)
        max_seg = max(1, int(c.get("max_segments") or 6))
        if seg < SORTIE_MIN_SEGMENTS:
            continue
        aid = str(c.get("alliance_id") or "").strip().lower()
        is_red_siren = seg >= max_seg
        item = {
            "clock_id": c["id"],
            "label": c["label"],
            "alliance_id": aid,
            "alliance_name": ALL_ALLIANCE_DISPLAY_NAMES.get(aid, aid.replace("-", " ").title()),
            "emblem_url": c.get("emblem_url") or resolve_alliance_emblem_url(aid),
            "segments": seg,
            "max_segments": max_seg,
            "status": c["status"],
            "alignment": c["alignment"],
            "effect_summary": c["effect_summary"],
            "is_red_siren": is_red_siren,
            "urgency": "red_siren" if is_red_siren else "sortie",
        }
        if is_red_siren:
            urgent_clocks.append(item)
        else:
            sortie_eligible_clocks.append(item)

    threat_clocks = [*urgent_clocks, *sortie_eligible_clocks]
    raw_active = campaign.get("active_siege")
    active_siege = copy.deepcopy(raw_active) if isinstance(raw_active, dict) else None
    if active_siege is not None and active_siege.get("status") in ("active", "awaiting_vanguard_combat"):
        active_siege["pending_choices"] = _build_phase_choices(character, active_siege)

    camp_won = int(campaign.get("sieges_won") or 0)
    stat_won = int((character.campaign_stats or {}).get("sieges_won") or 0)
    sieges_won = max(camp_won, stat_won)

    return {
        "has_active_campaign": True,
        "at_haven": at_haven,
        "red_siren_active": len(urgent_clocks) > 0,
        "urgent_clocks": urgent_clocks,
        "sortie_eligible_clocks": sortie_eligible_clocks,
        "threat_clocks": threat_clocks,
        "active_siege": active_siege,
        "haven_defenses": _build_haven_defenses_summary(character),
        "sieges_won": sieges_won,
        "can_launch_siege": bool(at_haven and active_siege is None and len(threat_clocks) > 0),
    }


def _build_vanguard_creature(
    alliance_id: str,
    character: CharacterSheet,
    *,
    is_red_siren: bool,
) -> dict[str, Any]:
    """Use an active Nemesis aligned with ``alliance_id`` if present, else a faction Vanguard Commander."""
    nemeses = get_campaign_nemeses_view(character)
    for nem in nemeses:
        if nem.get("status") != "defeated" and str(nem.get("alliance_id") or "").lower() == alliance_id:
            creature = build_nemesis_combat_creature(nem, character)
            creature["is_siege_vanguard"] = True
            creature["siege_alliance_id"] = alliance_id
            return creature

    spec = _VANGUARD_SPECS.get(alliance_id) or _VANGUARD_SPECS["the-iron-society"]
    alliance_name = ALL_ALLIANCE_DISPLAY_NAMES.get(alliance_id, alliance_id.replace("-", " ").title())
    emblem_url = resolve_alliance_emblem_url(alliance_id) or "/assets/images/alliances/the-iron-society.webp"
    hp_mult = float(get_active_campaign_modifiers(character)["enemy_hp_mult"])
    siren_hp_bonus = 6 if is_red_siren else 0
    hp = max(20, round((int(spec["hp"]) + siren_hp_bonus) * hp_mult))
    ac = max(2, int(spec["ac"]) - (1 if is_red_siren else 0))
    screen_hp = int(spec["energy_screen_hp"])
    display_name = f"{spec['name']} ({spec['title']})"

    abilities = [
        {
            "name": "Siege Vanguard Command",
            "description": f"Leads {alliance_name}'s assault column against Broken Spindle's duralloy gatehouse.",
        }
    ]
    if screen_hp > 0:
        abilities.append(
            {
                "name": "Energy Screen",
                "description": f"Absorbs up to {screen_hp} HP of incoming damage before hull breach.",
            }
        )

    return {
        "slug": f"siege-vanguard-{alliance_id}",
        "name": display_name,
        "base_species": f"{alliance_name} Vanguard",
        "image": spec["portrait_url"],
        "image_url": spec["portrait_url"],
        "emblem_url": emblem_url,
        "stats": {
            "armor_class": str(ac),
            "movement": "12m/turn",
            "hit_dice": f"{hp} Hit Points",
            "hit_points": hp,
            "number_appearing": "1",
        },
        "special_abilities": abilities,
        "description": (
            f"{alliance_name} siege commander assaulting Haven Outpost's gatehouse."
        ),
        "combat_profile": {
            "armor_class": ac,
            "hit_dice": int(spec["hd"]) + (1 if is_red_siren else 0),
            "mental_strength": 13,
            "morale": 11,
            "attack_mode": "all",
            "attacks": [
                {
                    "name": str(spec["attack_name"]),
                    "count": 1,
                    "damage_dice": str(spec["damage_dice"]),
                    "attack_type": "melee",
                    "flavor_kind": "slash",
                    "poison_intensity": None,
                    "poison_random": False,
                    "poison_paralytic": False,
                    "radiation_intensity": None,
                    "radiation_random": False,
                    "mental_attack_ms": None,
                    "special_note": "Siege-grade vanguard armament.",
                }
            ],
            "immunities": ["mental", "poison"] if alliance_id == "the-created" else [],
            "resistances": [f"Energy Screen ({screen_hp} HP)"] if screen_hp > 0 else [],
            "special_tactics": f"Holds the gatehouse breach for {alliance_name}.",
        },
        "is_custom": True,
        "is_siege_vanguard": True,
        "siege_alliance_id": alliance_id,
        "energy_screen_hp": screen_hp,
    }


def _build_siege_phases(
    alliance_name: str,
    prosperity_tier: int,
    vanguard_name: str,
) -> list[dict[str, Any]]:
    phase4_img = BASTION_PHASE_4_IMAGE if prosperity_tier >= 3 else SIEGE_PHASE_IMAGES[3]
    return [
        {
            "index": 0,
            "id": "outer_perimeter",
            "title": "Phase 1: Outer Perimeter Ambush",
            "scene_image": SIEGE_PHASE_IMAGES[0],
            "dc": 7,
            "gate_damage_on_fail": 2,
            "prompt": (
                f"Red flare shells crack above Broken Spindle as {alliance_name} outriders surge "
                "across the outer highway piers. Break their vanguard before they reach the wall!"
            ),
        },
        {
            "index": 1,
            "id": "palisade_breach",
            "title": "Phase 2: Duralloy Palisade Breach",
            "scene_image": SIEGE_PHASE_IMAGES[1],
            "dc": 8,
            "gate_damage_on_fail": 3,
            "prompt": (
                "Breaching charges slam against the duralloy gate frame while sappers haul scrap "
                "ram-frames through billowing phosphor smoke. Hold the palisade!"
            ),
        },
        {
            "index": 2,
            "id": "courtyard_triage",
            "title": "Phase 3: Courtyard Triage & Relay Counter-Hack",
            "scene_image": SIEGE_PHASE_IMAGES[2],
            "dc": 8,
            "gate_damage_on_fail": 3,
            "prompt": (
                "Raider radio traffic floods Haven's relay mast while defenders scramble for cover "
                "between the Med-Bay and Archive Hearth. Cut their coordination or rally the line!"
            ),
        },
        {
            "index": 3,
            "id": "vanguard_showdown",
            "title": "Phase 4: Gatehouse Vanguard Showdown",
            "scene_image": phase4_img,
            "dc": 9,
            "gate_damage_on_fail": 3,
            "prompt": (
                f"{vanguard_name} strides straight into the floodlit breach demanding Haven's yield. "
                "Duel the Vanguard, unleash combined defenses, or buy a tense ceasefire."
            ),
        },
    ]


def _build_phase_choices(
    character: CharacterSheet,
    siege: dict[str, Any],
) -> list[dict[str, Any]]:
    status = str(siege.get("status") or "active")
    if status != "active":
        return []
    phase_idx = max(0, min(3, int(siege.get("phase_index") or 0)))
    ranks = get_haven_upgrade_ranks(character)
    campaign = get_active_campaign(character)
    prosperity_tier = int((campaign or {}).get("haven_prosperity", {}).get("tier") or 0)
    gate_integrity = int(siege.get("gate_integrity") or 0)
    dx_mod = _attr_mod(character.attributes.dexterity)
    ps_mod = _attr_mod(character.attributes.physical_strength)
    in_mod = _attr_mod(character.attributes.intelligence)
    ch_mod = _attr_mod(character.attributes.charisma)
    choices: list[dict[str, Any]] = []

    if phase_idx == 0:
        if ranks["watchtower"] >= 1:
            is_auto = ranks["watchtower"] >= 2
            choices.append(
                {
                    "id": "watchtower_volley",
                    "label": (
                        "Watchtower Volley (Auto-Pass · R2+)"
                        if is_auto
                        else f"Watchtower Volley (+3 Check · 2d6{max(dx_mod, in_mod) + 3:+d} vs 7)"
                    ),
                    "tag": "Facility",
                    "style": "primary",
                    "hint": "Tilda's spotters rake the approaching column from the tower.",
                    "disabled": False,
                }
            )
        ram_veh = _operational_ram_vehicle(character)
        if ram_veh is not None:
            choices.append(
                {
                    "id": "motor_pool_ram",
                    "label": f"Motor Pool Ram: {ram_veh['name']} (+3 Check)",
                    "tag": "Vehicle",
                    "style": "primary" if not choices else "secondary",
                    "hint": f"Uses {ram_veh['name']} deflector shields ({ram_veh['shield_hp']} HP) vs DC 7.",
                    "disabled": False,
                }
            )
        choices.append(
            {
                "id": "perimeter_skirmish",
                "label": f"Perimeter Skirmish (2d6{dx_mod:+d} vs DC 7)",
                "tag": "DX Check",
                "style": "secondary" if choices else "primary",
                "hint": "Lead Haven's outriders across the overpass ruins.",
                "disabled": False,
            }
        )

    elif phase_idx == 1:
        if ranks["robot_bay"] >= 1:
            is_auto = ranks["robot_bay"] >= 2
            choices.append(
                {
                    "id": "robot_turret",
                    "label": (
                        "Cog's Perimeter Auto-Turret (Auto-Pass · R2+)"
                        if is_auto
                        else f"Cog's Perimeter Auto-Turret (+3 Check · 2d6{in_mod + 3:+d} vs 8)"
                    ),
                    "tag": "Facility",
                    "style": "primary",
                    "hint": "Automated twin-linked salvage turrets pin the breach crew.",
                    "disabled": False,
                }
            )
        companion = _living_companion(character)
        if companion is not None:
            choices.append(
                {
                    "id": "companion_flank",
                    "label": f"{companion.get('name', 'Companion')} Flank Intercept (+3 Check)",
                    "tag": "Companion",
                    "style": "primary" if not choices else "secondary",
                    "hint": "Companion robot sweeps the raider flank outside the palisade vs DC 8.",
                    "disabled": False,
                }
            )
        sig_mut = _signature_mutation_name(character)
        if sig_mut:
            choices.append(
                {
                    "id": "signature_mutation",
                    "label": f"Unleash {sig_mut} (+2 Check)",
                    "tag": "Mutation",
                    "style": "secondary",
                    "hint": f"Turn your mutation ({sig_mut}) against the sappers vs DC 8.",
                    "disabled": False,
                }
            )
        choices.append(
            {
                "id": "hold_palisade",
                "label": f"Hold the Palisade (2d6{ps_mod:+d} vs DC 8)",
                "tag": "PS Check",
                "style": "secondary" if choices else "primary",
                "hint": "Shoulder duralloy braces straight into the breach frame.",
                "disabled": False,
            }
        )

    elif phase_idx == 2:
        if ranks["archive_hearth"] >= 1:
            is_auto = ranks["archive_hearth"] >= 2
            choices.append(
                {
                    "id": "archive_jam",
                    "label": (
                        "Jam Raider Comms (Auto-Pass · R2+)"
                        if is_auto
                        else f"Jam Raider Comms (+3 IN · 2d6{in_mod + 3:+d} vs 8)"
                    ),
                    "tag": "Facility",
                    "style": "primary",
                    "hint": "Shaman Orla floods their shortwave channels with screaming static.",
                    "disabled": False,
                }
            )
        if ranks["med_bay"] >= 1:
            choices.append(
                {
                    "id": "med_bay_rally",
                    "label": "Doc Vex's Triage Rally (+2 Gate & +1d6 HP)",
                    "tag": "Auto-Rally",
                    "style": "primary" if not choices else "secondary",
                    "hint": "Patch defenders and hold the courtyard steady while advancing.",
                    "disabled": False,
                }
            )
        if ranks["solar_bench"] >= 1:
            choices.append(
                {
                    "id": "solar_fence",
                    "label": "Overcharge Perimeter Arc-Fences (+3 Check)",
                    "tag": "Facility",
                    "style": "secondary",
                    "hint": "Old Rustjaw routes solar bench voltage through the courtyard wire vs DC 8.",
                    "disabled": False,
                }
            )
        choices.append(
            {
                "id": "rally_militia",
                "label": f"Rally Haven Militia (2d6{ch_mod:+d} vs DC 8)",
                "tag": "CH Check",
                "style": "secondary" if choices else "primary",
                "hint": "Hold Broken Spindle's nerve with sheer frontier grit.",
                "disabled": False,
            }
        )

    else:
        vanguard_name = str((siege.get("vanguard_creature") or {}).get("name") or "Siege Vanguard")
        choices.append(
            {
                "id": "duel_vanguard",
                "label": f"Duel {vanguard_name} in Combat Arena",
                "tag": "Arena Duel",
                "style": "danger",
                "hint": "Defeat the Vanguard Commander in direct tactical combat.",
                "disabled": False,
            }
        )
        if prosperity_tier >= 2 or gate_integrity >= 7:
            best_mod = max(in_mod, ch_mod)
            choices.append(
                {
                    "id": "combined_barrage",
                    "label": f"Unleash Combined Haven Defenses (2d6{best_mod + prosperity_tier:+d} vs DC 9)",
                    "tag": "Barrage",
                    "style": "primary",
                    "hint": "Coordinate towers, relays, and gates to shatter the assault.",
                    "disabled": False,
                }
            )
        can_truce = int(character.domars) >= TRUCE_COST_DOMARS
        choices.append(
            {
                "id": "buy_off_raiders",
                "label": f"Buy Ceasefire Truce (-{TRUCE_COST_DOMARS} Domars)",
                "tag": "Parley",
                "style": "secondary",
                "hint": (
                    "Ends siege peacefully and pulls clock back -2 segments (no victory loot)."
                    if can_truce
                    else f"Requires {TRUCE_COST_DOMARS} Domars (you have {character.domars})."
                ),
                "disabled": not can_truce,
            }
        )

    return choices


def start_haven_siege(
    character: CharacterSheet,
    *,
    clock_id: str | None = None,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Start a 4-phase Haven Defense Siege against a 6/6 Red Siren or 4-5/6 Sortie threat clock."""
    if not has_active_campaign(character):
        raise CampaignConflictError("Start an active solo campaign before launching a Haven Siege.")
    if not is_explorer_at_haven(character):
        raise ValueError("Return to Haven Outpost (0, 0) to defend Broken Spindle.")

    campaign = get_active_campaign(character)
    assert campaign is not None
    existing = campaign.get("active_siege")
    if isinstance(existing, dict) and existing.get("status") in ("active", "awaiting_vanguard_combat"):
        raise CampaignConflictError("A Haven Defense Siege is already in progress.")

    status = get_haven_siege_status(character)
    threat_clocks = status["threat_clocks"]
    if not threat_clocks:
        raise ValueError(
            "No hostile or ambitious Faction Clock is at 4/6 or higher. Broken Spindle's perimeter is quiet."
        )

    selected: dict[str, Any] | None = None
    if clock_id:
        needle = str(clock_id).strip().lower()
        selected = next((c for c in threat_clocks if c["clock_id"] == needle), None)
        if selected is None:
            raise ValueError(f"Faction clock {clock_id!r} is not eligible for a Haven Siege or Sortie.")
    else:
        selected = threat_clocks[0]

    del rng
    alliance_id = str(selected["alliance_id"])
    alliance_name = str(selected["alliance_name"])
    prosperity_tier = int(campaign["haven_prosperity"]["tier"])
    max_gate = 10 + 2 * prosperity_tier
    vanguard = _build_vanguard_creature(
        alliance_id,
        character,
        is_red_siren=bool(selected["is_red_siren"]),
    )
    phases = _build_siege_phases(alliance_name, prosperity_tier, str(vanguard["name"]))
    kind_label = "Red Siren Siege" if selected["is_red_siren"] else "Proactive Defense Sortie"

    siege: dict[str, Any] = {
        "siege_id": f"sge-{uuid.uuid4().hex[:10]}",
        "clock_id": selected["clock_id"],
        "clock_label": selected["label"],
        "alliance_id": alliance_id,
        "alliance_name": alliance_name,
        "emblem_url": selected["emblem_url"],
        "is_red_siren": bool(selected["is_red_siren"]),
        "phase_index": 0,
        "gate_integrity": max_gate,
        "max_gate_integrity": max_gate,
        "phases": phases,
        "log": [
            {
                "phase": 0,
                "headline": f"{kind_label} Sounded!",
                "detail": (
                    f"{alliance_name} ({selected['label']} {selected['segments']}/{selected['max_segments']}) "
                    f"presses Broken Spindle! Gate Integrity: {max_gate}/{max_gate}."
                ),
                "outcome": "alert",
            }
        ],
        "status": "active",
        "vanguard_creature": vanguard,
        "pending_choices": [],
        "rewards": None,
    }
    siege["pending_choices"] = _build_phase_choices(character, siege)
    campaign["active_siege"] = siege
    campaign["campaign_revision"] = max(1, int(campaign.get("campaign_revision") or 1)) + 1
    updated_char = character.model_copy(deep=True, update={"solo_campaign": campaign})
    return (
        {
            "started": True,
            "siege": copy.deepcopy(siege),
            "siege_status": get_haven_siege_status(updated_char),
        },
        updated_char,
    )


def _complete_siege_victory(
    character: CharacterSheet,
    campaign: dict[str, Any],
    siege: dict[str, Any],
    *,
    data: GameData | None,
    rng: random.Random,
    headline: str,
    flavor: str,
) -> tuple[dict[str, Any], CharacterSheet]:
    working = character.model_copy(deep=True)
    camp_mods = get_active_campaign_modifiers(working)
    xp_mult = float(camp_mods["xp_mult"])
    domars_mult = float(camp_mods["domars_mult"])
    gate_integrity = int(siege.get("gate_integrity") or 0)

    # Pull attacking Faction Clock back to 2/6 (clearing completed surcharges).
    clock_id = str(siege["clock_id"])
    clock_state = campaign["factions"]["clocks"].get(clock_id)
    old_seg = 0
    new_seg = 2
    if isinstance(clock_state, dict):
        old_seg = int(clock_state.get("segments") or 0)
        max_seg = max(1, int(clock_state.get("max_segments") or 6))
        new_seg = min(old_seg, 2)
        clock_state["segments"] = new_seg
        clock_state["status"] = _clock_status_for_segments(new_seg, max_seg)

    base_domars = 180 + (50 if gate_integrity >= 8 else 0)
    new_domars, domars_awarded = _safe_add_domars(working.domars, round(base_domars * domars_mult))
    working = working.model_copy(update={"domars": new_domars})
    xp_res, working = award_experience(
        working,
        round(400 * xp_mult),
        reason=f"Defended Haven Outpost against {siege['alliance_name']}",
    )
    xp_awarded = int(xp_res["xp_awarded"])

    relic_name: str | None = None
    if gate_integrity >= 7:
        salvage = _roll_vault_artifact(data, charts=("B", "C"), rng=rng)
        working, _inv_idx, relic_name = _store_cloaked_relic(
            working,
            salvage,
            source_label=f"Haven Siege Spoils ({siege['alliance_name']})",
        )

    new_sieges_won = max(int(campaign.get("sieges_won") or 0), int((working.campaign_stats or {}).get("sieges_won") or 0)) + 1
    campaign["sieges_won"] = new_sieges_won
    updated_stats = _bump_sieges_won_stat(working)

    titles = list(working.explorer_titles or [])
    titles_unlocked: list[str] = []
    if "Defender of Broken Spindle" not in titles:
        titles.append("Defender of Broken Spindle")
        titles_unlocked.append("Defender of Broken Spindle")
    if new_sieges_won >= 2 and "Bulwark of Haven" not in titles:
        titles.append("Bulwark of Haven")
        titles_unlocked.append("Bulwark of Haven")

    relic_note = f", Relic: {relic_name}" if relic_name else ""
    title_note = f", Title(s): {', '.join(titles_unlocked)}" if titles_unlocked else ""
    summary = (
        f"Broken Spindle holds ({gate_integrity}/{siege['max_gate_integrity']} Gate Integrity)! "
        f"{siege['clock_label']} knocked back {old_seg}/6 -> {new_seg}/6. "
        f"Awarded +{xp_awarded} XP, +{domars_awarded} Domars{relic_note}{title_note}."
    )
    rewards = {
        "status": "victory",
        "xp_awarded": xp_awarded,
        "domars_awarded": domars_awarded,
        "relic_name": relic_name,
        "clock_id": clock_id,
        "clock_old_segments": old_seg,
        "clock_new_segments": new_seg,
        "gate_integrity": gate_integrity,
        "max_gate_integrity": int(siege["max_gate_integrity"]),
        "sieges_won": new_sieges_won,
        "titles_unlocked": titles_unlocked,
        "summary": summary,
    }
    campaign["active_siege"] = None
    campaign["campaign_revision"] = max(1, int(campaign.get("campaign_revision") or 1)) + 1
    _append_world_event(
        campaign,
        tag="SIEGE VICTORY",
        headline=headline,
        detail=summary,
        clock_id=clock_id,
    )
    updated_journal = _prepend_campaign_journal(
        working,
        day=int(campaign.get("campaign_day") or 1),
        event_type="siege_victory",
        title=headline,
        flavor=flavor,
        mechanics=summary,
    )
    updated_char = working.model_copy(
        deep=True,
        update={
            "solo_campaign": campaign,
            "campaign_stats": updated_stats,
            "explorer_titles": titles,
            "campaign_journal": updated_journal,
        },
    )
    return (
        {
            "resolved": True,
            "outcome": "victory",
            "siege_status": get_haven_siege_status(updated_char),
            "siege_summary": rewards,
            "rewards": rewards,
            "summary": summary,
        },
        updated_char,
    )


def _complete_siege_breach(
    character: CharacterSheet,
    campaign: dict[str, Any],
    siege: dict[str, Any],
    *,
    tag: str,
    headline: str,
    flavor: str,
) -> tuple[dict[str, Any], CharacterSheet]:
    working = character.model_copy(deep=True)
    tribute = min(BREACH_MAX_TRIBUTE_DOMARS, int(working.domars * 0.15))
    new_domars = max(0, int(working.domars) - tribute)

    clock_id = str(siege["clock_id"])
    clock_state = campaign["factions"]["clocks"].get(clock_id)
    old_seg = 0
    new_seg = 3
    if isinstance(clock_state, dict):
        old_seg = int(clock_state.get("segments") or 0)
        max_seg = max(1, int(clock_state.get("max_segments") or 6))
        new_seg = min(old_seg, 3)
        clock_state["segments"] = new_seg
        clock_state["status"] = _clock_status_for_segments(new_seg, max_seg)

    summary = (
        f"Haven's perimeter fell to {siege['alliance_name']}. "
        f"Lost {tribute} Domars in tribute; {siege['clock_label']} dropped {old_seg}/6 -> {new_seg}/6 so Haven can recover."
    )
    result_summary = {
        "status": "breached",
        "tribute_lost_domars": tribute,
        "clock_id": clock_id,
        "clock_old_segments": old_seg,
        "clock_new_segments": new_seg,
        "summary": summary,
    }
    campaign["active_siege"] = None
    campaign["campaign_revision"] = max(1, int(campaign.get("campaign_revision") or 1)) + 1
    _append_world_event(
        campaign,
        tag=tag,
        headline=headline,
        detail=summary,
        clock_id=clock_id,
    )
    updated_journal = _prepend_campaign_journal(
        working,
        day=int(campaign.get("campaign_day") or 1),
        event_type="siege_breached",
        title=headline,
        flavor=flavor,
        mechanics=summary,
    )
    updated_char = working.model_copy(
        deep=True,
        update={
            "domars": new_domars,
            "solo_campaign": campaign,
            "campaign_journal": updated_journal,
        },
    )
    return (
        {
            "resolved": True,
            "outcome": "breached",
            "siege_status": get_haven_siege_status(updated_char),
            "siege_summary": result_summary,
            "summary": summary,
        },
        updated_char,
    )


def perform_haven_siege_action(
    data: GameData | None,
    character: CharacterSheet,
    choice_id: str,
    *,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Resolve one phase action inside an active 4-phase Haven Defense Siege."""
    if not has_active_campaign(character):
        raise CampaignConflictError("No active solo campaign.")
    campaign = get_active_campaign(character)
    assert campaign is not None
    siege = campaign.get("active_siege")
    if not isinstance(siege, dict):
        raise CampaignConflictError("No Haven Defense Siege is currently active.")
    if siege.get("status") == "awaiting_vanguard_combat":
        raise CampaignConflictError(
            "Finish your Gatehouse Vanguard duel (or abandon the siege) before taking another siege action."
        )
    if siege.get("status") != "active":
        raise CampaignConflictError("This Haven Defense Siege is already resolved.")

    clean_choice = str(choice_id or "").strip().lower()
    available = _build_phase_choices(character, siege)
    matched = next((c for c in available if c["id"] == clean_choice), None)
    if matched is None:
        raise ValueError(f"Choice {choice_id!r} is not available in the current siege phase.")
    if matched.get("disabled"):
        raise ValueError(str(matched.get("hint") or f"Choice {choice_id!r} is currently unavailable."))

    generator = rng if rng is not None else random.Random()
    phase_idx = max(0, min(3, int(siege.get("phase_index") or 0)))
    phase = siege["phases"][phase_idx]
    dc = int(phase["dc"])
    ranks = get_haven_upgrade_ranks(character)
    prosperity_tier = int(campaign["haven_prosperity"]["tier"])
    dx_mod = _attr_mod(character.attributes.dexterity)
    ps_mod = _attr_mod(character.attributes.physical_strength)
    in_mod = _attr_mod(character.attributes.intelligence)
    ch_mod = _attr_mod(character.attributes.charisma)
    working = character.model_copy(deep=True)

    # Phase 4 choices handled explicitly.
    if phase_idx == 3:
        if clean_choice == "duel_vanguard":
            siege["status"] = "awaiting_vanguard_combat"
            siege["pending_choices"] = []
            siege["log"].append(
                {
                    "phase": 3,
                    "headline": "Vanguard Duel Initiated!",
                    "detail": f"Stepping into the breach to confront {siege['vanguard_creature']['name']}!",
                    "outcome": "combat",
                }
            )
            campaign["active_siege"] = siege
            campaign["campaign_revision"] = max(1, int(campaign.get("campaign_revision") or 1)) + 1
            updated_char = working.model_copy(deep=True, update={"solo_campaign": campaign})
            return (
                {
                    "resolved": False,
                    "outcome": "awaiting_vanguard_combat",
                    "launch_combat_creature": copy.deepcopy(siege["vanguard_creature"]),
                    "siege": copy.deepcopy(siege),
                    "siege_status": get_haven_siege_status(updated_char),
                },
                updated_char,
            )

        if clean_choice == "buy_off_raiders":
            ch_roll = roll_dice(2, 6, rng=generator) + ch_mod
            new_domars = max(0, int(working.domars) - TRUCE_COST_DOMARS)
            clock_id = str(siege["clock_id"])
            clock_state = campaign["factions"]["clocks"].get(clock_id)
            old_seg = 0
            new_seg = 0
            if isinstance(clock_state, dict):
                old_seg = int(clock_state.get("segments") or 0)
                max_seg = max(1, int(clock_state.get("max_segments") or 6))
                new_seg = max(0, old_seg - 2)
                clock_state["segments"] = new_seg
                clock_state["status"] = _clock_status_for_segments(new_seg, max_seg)

            summary = (
                f"Paid {TRUCE_COST_DOMARS} Domars (CH parley {ch_roll}) for a tense ceasefire with "
                f"{siege['alliance_name']}. {siege['clock_label']} pulled back {old_seg}/6 -> {new_seg}/6."
            )
            campaign["active_siege"] = None
            campaign["campaign_revision"] = max(1, int(campaign.get("campaign_revision") or 1)) + 1
            _append_world_event(
                campaign,
                tag="SIEGE TRUCE",
                headline=f"Ceasefire Bought Against {siege['alliance_name']}",
                detail=summary,
                clock_id=clock_id,
            )
            updated_journal = _prepend_campaign_journal(
                working,
                day=int(campaign.get("campaign_day") or 1),
                event_type="siege_truce",
                title=f"Ceasefire at Haven: {siege['alliance_name']}",
                flavor=f"Stamped Domars change hands across the rubble as {siege['alliance_name']} withdraws.",
                mechanics=summary,
            )
            updated_char = working.model_copy(
                deep=True,
                update={
                    "domars": new_domars,
                    "solo_campaign": campaign,
                    "campaign_journal": updated_journal,
                },
            )
            truce_summary = {
                "status": "truce",
                "cost_domars": TRUCE_COST_DOMARS,
                "clock_id": clock_id,
                "clock_old_segments": old_seg,
                "clock_new_segments": new_seg,
                "summary": summary,
            }
            return (
                {
                    "resolved": True,
                    "outcome": "truce",
                    "siege_status": get_haven_siege_status(updated_char),
                    "siege_summary": truce_summary,
                    "summary": summary,
                },
                updated_char,
            )

        # combined_barrage
        raw = roll_dice(2, 6, rng=generator)
        bonus = max(in_mod, ch_mod) + prosperity_tier
        total = raw + bonus
        if total >= dc:
            siege["log"].append(
                {
                    "phase": 3,
                    "headline": "Combined Haven Defenses Shatter the Vanguard!",
                    "detail": f"Rolled 2d6 ({raw}) {bonus:+d} = {total} vs DC {dc} — raiders rout!",
                    "outcome": "success",
                }
            )
            return _complete_siege_victory(
                working,
                campaign,
                siege,
                data=data,
                rng=generator,
                headline=f"Broken Spindle Repels {siege['alliance_name']}!",
                flavor=(
                    f"Watchtower flares, relay static, and palisade volleys fire as one! "
                    f"{siege['alliance_name']} breaks and flees from Haven Outpost."
                ),
            )
        dmg = int(phase["gate_damage_on_fail"])
        siege["gate_integrity"] = max(0, int(siege["gate_integrity"]) - dmg)
        siege["log"].append(
            {
                "phase": 3,
                "headline": "Barrage Falls Short!",
                "detail": (
                    f"Rolled 2d6 ({raw}) {bonus:+d} = {total} vs DC {dc}. "
                    f"Gate Integrity -{dmg} ({siege['gate_integrity']}/{siege['max_gate_integrity']})."
                ),
                "outcome": "fail",
            }
        )
        if siege["gate_integrity"] <= 0:
            return _complete_siege_breach(
                working,
                campaign,
                siege,
                tag="HAVEN BREACHED",
                headline=f"Gatehouse Breached by {siege['alliance_name']}!",
                flavor="Smoke pours across Broken Spindle's square as the outer duralloy frame snaps inward.",
            )
        siege["pending_choices"] = _build_phase_choices(working, siege)
        campaign["active_siege"] = siege
        campaign["campaign_revision"] = max(1, int(campaign.get("campaign_revision") or 1)) + 1
        updated_char = working.model_copy(deep=True, update={"solo_campaign": campaign})
        return (
            {
                "resolved": False,
                "outcome": "phase_failed",
                "siege": copy.deepcopy(siege),
                "siege_status": get_haven_siege_status(updated_char),
            },
            updated_char,
        )

    # Phases 0, 1, 2
    auto_pass = False
    check_bonus = 0
    action_label = matched["label"]
    extra_note = ""

    if clean_choice == "watchtower_volley":
        auto_pass = ranks["watchtower"] >= 2
        check_bonus = max(dx_mod, in_mod) + 3
    elif clean_choice == "motor_pool_ram":
        check_bonus = max(dx_mod, 0) + 3
    elif clean_choice == "perimeter_skirmish":
        check_bonus = dx_mod
    elif clean_choice == "robot_turret":
        auto_pass = ranks["robot_bay"] >= 2
        check_bonus = in_mod + 3
    elif clean_choice == "companion_flank":
        check_bonus = 3
    elif clean_choice == "signature_mutation":
        check_bonus = 2
    elif clean_choice == "hold_palisade":
        check_bonus = ps_mod
    elif clean_choice == "archive_jam":
        auto_pass = ranks["archive_hearth"] >= 2
        check_bonus = in_mod + 3
    elif clean_choice == "med_bay_rally":
        auto_pass = True
        heal = roll_dice(1, 6, rng=generator)
        old_hp = int(working.current_hp)
        new_hp = min(int(working.max_hp), old_hp + heal)
        working = working.model_copy(update={"current_hp": new_hp})
        old_gate = int(siege["gate_integrity"])
        siege["gate_integrity"] = min(int(siege["max_gate_integrity"]), old_gate + 2)
        extra_note = (
            f" Restored Gate Integrity +{siege['gate_integrity'] - old_gate} "
            f"({siege['gate_integrity']}/{siege['max_gate_integrity']}) and healed +{new_hp - old_hp} HP."
        )
    elif clean_choice == "solar_fence":
        check_bonus = 3
    else:  # rally_militia
        check_bonus = ch_mod

    if auto_pass:
        succeeded = True
        detail = f"{action_label} succeeded automatically!{extra_note}"
    else:
        raw = roll_dice(2, 6, rng=generator)
        total = raw + check_bonus
        succeeded = total >= dc
        if succeeded:
            detail = f"Rolled 2d6 ({raw}) {check_bonus:+d} = {total} vs DC {dc} — line holds!{extra_note}"
        else:
            dmg = int(phase["gate_damage_on_fail"])
            siege["gate_integrity"] = max(0, int(siege["gate_integrity"]) - dmg)
            detail = (
                f"Rolled 2d6 ({raw}) {check_bonus:+d} = {total} vs DC {dc} — breach pressure! "
                f"Gate Integrity -{dmg} ({siege['gate_integrity']}/{siege['max_gate_integrity']})."
            )

    siege["log"].append(
        {
            "phase": phase_idx,
            "headline": f"{phase['title']} — {'Held' if succeeded else 'Strained'}",
            "detail": detail,
            "outcome": "success" if succeeded else "fail",
        }
    )

    if int(siege["gate_integrity"]) <= 0:
        return _complete_siege_breach(
            working,
            campaign,
            siege,
            tag="HAVEN BREACHED",
            headline=f"Gatehouse Breached by {siege['alliance_name']}!",
            flavor="Raiders crack the outer palisade before the final stand can form.",
        )

    siege["phase_index"] = min(3, phase_idx + 1)
    siege["pending_choices"] = _build_phase_choices(working, siege)
    campaign["active_siege"] = siege
    campaign["campaign_revision"] = max(1, int(campaign.get("campaign_revision") or 1)) + 1
    updated_char = working.model_copy(deep=True, update={"solo_campaign": campaign})
    return (
        {
            "resolved": False,
            "outcome": "phase_succeeded" if succeeded else "phase_failed",
            "phase_succeeded": succeeded,
            "siege": copy.deepcopy(siege),
            "siege_status": get_haven_siege_status(updated_char),
        },
        updated_char,
    )


def resolve_haven_siege_combat_return(
    data: GameData | None,
    character: CharacterSheet,
    *,
    outcome: str,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Resolve returning from the Gatehouse Vanguard Combat Arena duel."""
    if not has_active_campaign(character):
        raise CampaignConflictError("No active solo campaign.")
    campaign = get_active_campaign(character)
    assert campaign is not None
    siege = campaign.get("active_siege")
    if not isinstance(siege, dict) or siege.get("status") != "awaiting_vanguard_combat":
        raise CampaignConflictError("No Gatehouse Vanguard duel is currently pending.")

    clean_outcome = str(outcome or "").strip().lower()
    if clean_outcome not in ("victory", "fled", "defeat"):
        raise ValueError(f"Unsupported combat return outcome {outcome!r}.")

    generator = rng if rng is not None else random.Random()
    vanguard_name = str((siege.get("vanguard_creature") or {}).get("name") or "Siege Vanguard")
    if clean_outcome == "victory":
        siege["log"].append(
            {
                "phase": 3,
                "headline": f"Defeated {vanguard_name}!",
                "detail": "The assaulting column shatters upon watching their Vanguard fall.",
                "outcome": "success",
            }
        )
        return _complete_siege_victory(
            character,
            campaign,
            siege,
            data=data,
            rng=generator,
            headline=f"Vanguard Slain: {vanguard_name}!",
            flavor=(
                f"Standing over {vanguard_name} in the glowing gatehouse dust, "
                f"{character.name or 'Explorer'} raises Haven's banner high as the raiders scatter."
            ),
        )

    return _complete_siege_breach(
        character,
        campaign,
        siege,
        tag="HAVEN BREACHED",
        headline=f"Haven Breached by {vanguard_name}!",
        flavor=(
            f"Driven back from the gatehouse by {vanguard_name}, Broken Spindle pays tribute "
            "to spare its defenders."
        ),
    )


def abandon_haven_siege(
    character: CharacterSheet,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Abandon an active Haven Defense Siege, applying bounded tribute and resetting clock to 3/6."""
    if not has_active_campaign(character):
        raise CampaignConflictError("No active solo campaign.")
    campaign = get_active_campaign(character)
    assert campaign is not None
    siege = campaign.get("active_siege")
    if not isinstance(siege, dict):
        raise CampaignConflictError("No Haven Defense Siege is currently active to abandon.")
    return _complete_siege_breach(
        character,
        campaign,
        siege,
        tag="SIEGE ABANDONED",
        headline=f"Defense Abandoned: {siege['alliance_name']}",
        flavor="With the gates buckling and horns blaring across the dusk, Haven cuts a hasty tribute to end the siege.",
    )
