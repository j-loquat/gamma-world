"""Companion robot combat turn, degradation, medical patch, and damage helpers."""

from __future__ import annotations

import random
import re
import time
from typing import Any

from app.engine.combat_flavor import (
    narrate_companion_attack,
    narrate_companion_damaged,
    narrate_companion_immunity,
    narrate_companion_medical_patch,
    narrate_companion_start,
    narrate_monster_attack,
)
from app.engine.data_store import GameData
from app.engine.dice import parse_and_roll, roll_dice
from app.engine.logistics import compute_companion_bond_info
from app.engine.matrices import resolve_physical_attack_m2
from app.engine.workshop import normalize_companion_robot


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


def _apply_energy_screen(
    damage: int,
    target_hp: int,
    screen_hp: int,
    *,
    instant_kill: bool = False,
) -> tuple[int, int, int, bool]:
    """Absorb incoming damage through an enemy's Energy Screen before touching chassis HP.

    Returns (screen_absorbed, new_screen_hp, new_target_hp, target_defeated).
    """
    safe_screen = max(0, int(screen_hp or 0))
    safe_damage = max(0, int(damage or 0))
    if instant_kill:
        if safe_screen > 0:
            if safe_damage > 0:
                absorbed = min(safe_screen, safe_damage)
                new_screen = safe_screen - absorbed
                hull_dmg = safe_damage - absorbed
                new_hp = max(0, target_hp - hull_dmg)
                return absorbed, new_screen, new_hp, new_hp <= 0
            return 0, safe_screen, target_hp, target_hp <= 0
        return 0, 0, 0, True

    absorbed = min(safe_screen, safe_damage)
    new_screen = safe_screen - absorbed
    hull_dmg = safe_damage - absorbed
    new_hp = max(0, target_hp - hull_dmg)
    return absorbed, new_screen, new_hp, new_hp <= 0


def compute_companion_degradation_tier(robot: dict[str, Any]) -> int:
    """Compute companion targeting degradation penalty (0 to 3) from HP lost."""
    max_hp = max(1, int(robot["max_hp"]))
    cur_hp = max(0, int(robot["current_hp"]))
    quarter_thresh = max(1, int(robot.get("quarter_hp_threshold") or max(1, max_hp // 4)))
    lost_hp = max(0, max_hp - cur_hp)
    return min(3, lost_hp // quarter_thresh)


def _estimate_dice_avg(expr: str) -> float:
    """Estimate average damage of a simple dice expression like '2d6+1' or '1d8'."""
    match = re.match(r"^\s*(\d+)d(\d+)(?:\s*([+-])\s*(\d+))?\s*$", str(expr or ""), re.IGNORECASE)
    if not match:
        return 3.5
    count = int(match.group(1))
    sides = int(match.group(2))
    bonus = int(match.group(4) or 0)
    if match.group(3) == "-":
        bonus = -bonus
    return count * (sides + 1) / 2.0 + bonus


def _match_companion_attack_immunity(
    attack: dict[str, Any],
    target_immunities: list[str] | None,
) -> str | None:
    if not target_immunities:
        return None
    tags = {str(t).strip().lower() for t in target_immunities if str(t).strip()}
    if not tags:
        return None
    name_l = str(attack.get("name") or "").lower()
    kind_l = str(attack.get("flavor_kind") or "").lower()
    combined = f"{name_l} {kind_l}"
    if "laser" in tags and (kind_l == "laser" or "laser" in name_l):
        return "laser"
    if ("heat" in tags or "fire" in tags) and any(
        tok in combined for tok in ("flame", "fire", "heat", "torch", "incinerator", "blaster", "plasma")
    ):
        return "heat" if "heat" in tags else "fire"
    if "sonic" in tags and ("sonic" in combined or kind_l == "vibro" or "vibro" in name_l):
        return "sonic"
    if ("electrical" in tags or "electricity" in tags) and any(
        tok in combined for tok in ("electric", "stun", "paralysis")
    ):
        return "electrical" if "electrical" in tags else "electricity"
    if "energy" in tags and kind_l in ("laser", "blaster", "energy", "stun"):
        return "energy"
    return None


def build_companion_start_entries(
    companion_robot: dict[str, Any],
    explorer_label: str,
    *,
    rng: random.Random,
) -> tuple[str, dict[str, Any]]:
    """Build the combat-start mechanics string and log entry for an active companion robot."""
    screen_note = (
        f", Screen {companion_robot['energy_screen_hp']}/{companion_robot['energy_screen_max_hp']} HP"
        if int(companion_robot.get("energy_screen_max_hp") or 0) > 0
        else ""
    )
    comp_mechanics = (
        f"Companion Robot {companion_robot['name']} deployed "
        f"(AC {companion_robot['armor_class']}, HD {companion_robot['hit_dice']}, "
        f"{companion_robot['current_hp']}/{companion_robot['max_hp']} HP{screen_note})."
    )
    comp_flavor = narrate_companion_start(
        companion_robot["name"],
        explorer_label,
        rng=rng,
    )
    log_entry = {
        "tone": "ok",
        "flavor": comp_flavor,
        "mechanics": comp_mechanics,
        "text": comp_mechanics,
    }
    return comp_mechanics, log_entry


def resolve_companion_medical_patch(
    robot: dict[str, Any],
    *,
    actor_explorer: str,
    explorer_hp: int,
    explorer_max_hp: int,
    has_auto_triage: bool,
    degradation_tier: int,
    rng: random.Random,
) -> dict[str, Any]:
    """Resolve a companion robot's once-per-encounter Medical Patch turn."""
    patch_dice_count = 2 if has_auto_triage else 1
    heal_roll = roll_dice(patch_dice_count, 6, rng=rng)
    new_explorer_hp = min(explorer_max_hp, explorer_hp + heal_roll)
    healed = max(0, new_explorer_hp - explorer_hp)
    flavor_line = narrate_companion_medical_patch(
        robot["name"],
        actor_explorer,
        healed,
        rng=rng,
    )
    triage_tag = " [Auto-Triage]" if has_auto_triage else ""
    mechanics_line = (
        f"{robot['name']} Medical Patch{triage_tag} ({patch_dice_count}d6={heal_roll}): "
        f"{actor_explorer} HP {explorer_hp} -> {new_explorer_hp}/{explorer_max_hp} "
        f"(+{healed} HP, 1/encounter used)."
    )
    return {
        "acted": True,
        "action_kind": "medical_patch",
        "target_index": None,
        "target_name": actor_explorer,
        "weapon_name": "Medical Patch",
        "hit": True,
        "damage": 0,
        "screen_absorbed": 0,
        "target_new_energy_screen_hp": 0,
        "target_new_hp": None,
        "target_defeated": False,
        "target_stunned_turns": 0,
        "explorer_healed": healed,
        "new_explorer_hp": new_explorer_hp,
        "medical_patch_used": True,
        "degradation_tier": degradation_tier,
        "companion_robot": robot,
        "flavor_line": flavor_line,
        "mechanics_line": mechanics_line,
        "log": flavor_line,
        "summary": mechanics_line,
    }


def resolve_companion_robot_turn(
    data: GameData,
    companion_robot: dict[str, Any] | None,
    living_monsters: list[dict[str, Any]],
    target_index: int | None = None,
    explorer_name: str = "Explorer",
    explorer_hp: int = 10,
    explorer_max_hp: int = 10,
    medical_patch_used: bool = False,
    target_energy_screen_hp: int | None = None,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Resolve the explorer's active companion robot's automatic combat turn."""
    generator = rng if rng is not None else random.Random()
    actor_explorer = (explorer_name or "Explorer").strip() or "Explorer"

    if companion_robot is None:
        return {
            "acted": False,
            "action_kind": "none",
            "target_index": None,
            "target_name": None,
            "weapon_name": None,
            "hit": False,
            "damage": 0,
            "screen_absorbed": 0,
            "target_new_energy_screen_hp": 0,
            "target_new_hp": None,
            "target_defeated": False,
            "target_stunned_turns": 0,
            "explorer_healed": 0,
            "new_explorer_hp": explorer_hp,
            "medical_patch_used": medical_patch_used,
            "degradation_tier": 0,
            "companion_robot": None,
            "flavor_line": "",
            "mechanics_line": "",
            "log": "",
            "summary": "",
        }

    robot = normalize_companion_robot(companion_robot)
    cur_hp = max(0, int(robot["current_hp"]))
    degradation_tier = compute_companion_degradation_tier(robot)

    alive_monsters = [
        m
        for m in (living_monsters or [])
        if m.get("alive", True) and int(m.get("hp", m.get("current_hp", 0)) or 0) > 0
    ]

    if robot["status"] == "destroyed" or cur_hp <= 0 or not alive_monsters:
        return {
            "acted": False,
            "action_kind": "none",
            "target_index": None,
            "target_name": None,
            "weapon_name": None,
            "hit": False,
            "damage": 0,
            "screen_absorbed": 0,
            "target_new_energy_screen_hp": 0,
            "target_new_hp": None,
            "target_defeated": False,
            "target_stunned_turns": 0,
            "explorer_healed": 0,
            "new_explorer_hp": explorer_hp,
            "medical_patch_used": medical_patch_used,
            "degradation_tier": degradation_tier,
            "companion_robot": robot,
            "flavor_line": "",
            "mechanics_line": "",
            "log": "",
            "summary": "",
        }

    features = set(robot.get("features") or [])
    bond_info = compute_companion_bond_info(robot)
    installed_modules = set(bond_info["installed_modules"])
    has_auto_triage = "auto-triage" in installed_modules

    # Smart AI #1: Medical Patch if explorer is hurt below 50% HP (once per encounter)
    if (
        ("medical_patch" in features or has_auto_triage)
        and not medical_patch_used
        and 0 < explorer_hp < (explorer_max_hp * 0.5)
    ):
        return resolve_companion_medical_patch(
            robot,
            actor_explorer=actor_explorer,
            explorer_hp=explorer_hp,
            explorer_max_hp=explorer_max_hp,
            has_auto_triage=has_auto_triage,
            degradation_tier=degradation_tier,
            rng=generator,
        )

    # Smart AI #2: Select target (preferred target_index if alive, else lowest-HP living monster)
    target: dict[str, Any] | None = None
    if target_index is not None:
        target = next(
            (m for m in alive_monsters if int(m.get("index", -1)) == int(target_index)),
            None,
        )
    if target is None:
        target = min(
            alive_monsters,
            key=lambda m: (
                int(m.get("hp", m.get("current_hp", 9999)) or 9999),
                int(m.get("index", 0) or 0),
            ),
        )

    resolved_target_index = int(target.get("index", 1))
    target_name = str(target.get("name") or target.get("label") or f"Target #{resolved_target_index}")
    target_hp = max(0, int(target.get("hp", target.get("current_hp", 10)) or 0))
    resolved_screen_hp = (
        max(0, int(target_energy_screen_hp))
        if target_energy_screen_hp is not None
        else max(0, int(target.get("energy_screen_hp", 0) or 0))
    )
    target_ac = _clamp(int(target.get("ac", 10) or 10), 1, 10)
    target_immunities = target.get("immunities") if isinstance(target.get("immunities"), list) else []
    target_already_stunned = int(target.get("stunned_turns", 0) or 0) > 0

    # Smart AI #3: Select attack (prefer stun ~35% if target isn't stunned, else highest average damage)
    robot_attacks = list(robot.get("attacks") or [])
    if not robot_attacks:
        robot_attacks = [
            {
                "name": "Manipulator Claw",
                "damage_dice": "1d8",
                "attack_type": "melee",
                "flavor_kind": "blunt",
                "stun_turns": 0,
            }
        ]

    stun_attacks = [a for a in robot_attacks if int(a.get("stun_turns", 0) or 0) > 0]
    best_dmg_attack = max(robot_attacks, key=lambda a: _estimate_dice_avg(str(a.get("damage_dice") or "1d6")))
    if stun_attacks and not target_already_stunned and generator.random() < 0.35:
        chosen_attack = stun_attacks[0]
    else:
        chosen_attack = best_dmg_attack

    weapon_name = str(chosen_attack.get("name") or "Weapon")
    damage_dice = str(chosen_attack.get("damage_dice") or "1d8")
    flavor_kind = str(chosen_attack.get("flavor_kind") or "generic")
    weapon_stun = max(0, int(chosen_attack.get("stun_turns", 0) or 0))

    hit_dice = max(1, int(robot["hit_dice"]))
    sensor_bonus = 1 if "sensor_targeting" in features else 0
    bond_to_hit_bonus = int(bond_info["to_hit_bonus"])
    bond_damage_bonus = int(bond_info["damage_bonus"])
    module_to_hit_bonus = 2 if "targeting-bus" in installed_modules else 0
    module_damage_bonus = 2 if "targeting-bus" in installed_modules else 0
    to_hit_mod = sensor_bonus + bond_to_hit_bonus + module_to_hit_bonus - degradation_tier

    m2 = resolve_physical_attack_m2(
        data,
        attacker_hd=hit_dice,
        target_ac=target_ac,
        rng=generator,
    )
    raw_roll = int(m2["raw_roll"])
    needed_roll = int(m2["needed_roll"])
    hd_bracket = str(m2["hd_bracket"])
    modified_roll = raw_roll + to_hit_mod
    hit = modified_roll >= needed_roll

    mod_parts: list[str] = []
    if sensor_bonus:
        mod_parts.append("+1 Sensor Targeting")
    if bond_to_hit_bonus:
        mod_parts.append(f"+{bond_to_hit_bonus} Bond")
    if module_to_hit_bonus:
        mod_parts.append(f"+{module_to_hit_bonus} Targeting Bus")
    if degradation_tier:
        mod_parts.append(f"-{degradation_tier} Degradation")
    mod_note = f" ({', '.join(mod_parts)} -> {modified_roll})" if mod_parts else ""

    damage = 0
    screen_absorbed = 0
    target_new_energy_screen_hp = resolved_screen_hp
    target_new_hp = target_hp
    target_defeated = False
    target_stunned_turns = 0
    immune_tag: str | None = None

    if hit:
        immune_tag = _match_companion_attack_immunity(chosen_attack, target_immunities)
        if immune_tag is not None:
            hit = False
            damage = 0
            mechanics_line = (
                f"{robot['name']} {weapon_name} vs {target_name} (HD {hit_dice} [{hd_bracket}] vs AC {target_ac}: "
                f"rolled {raw_roll}{mod_note} vs {needed_roll}+) -> NO EFFECT (target immune to {immune_tag})."
            )
            flavor_line = (
                f"{robot['name']}'s {weapon_name} strikes {target_name}, "
                f"but the foe shrugs it off completely (immune to {immune_tag})!"
            )
        else:
            rolled = parse_and_roll(damage_dice, rng=generator)
            total_dmg_bonus = bond_damage_bonus + module_damage_bonus
            damage = max(1, rolled.total + total_dmg_bonus)
            screen_absorbed, target_new_energy_screen_hp, target_new_hp, target_defeated = _apply_energy_screen(
                damage, target_hp, resolved_screen_hp
            )
            target_stunned_turns = weapon_stun
            if target_defeated:
                robot["kills"] = int(robot.get("kills") or 0) + 1
            screen_note = (
                f", {screen_absorbed} absorbed by Energy Screen ({target_new_energy_screen_hp} left)"
                if screen_absorbed > 0
                else ""
            )
            dmg_bonus_parts: list[str] = []
            if bond_damage_bonus:
                dmg_bonus_parts.append(f"+{bond_damage_bonus} Bond")
            if module_damage_bonus:
                dmg_bonus_parts.append(f"+{module_damage_bonus} Targeting Bus")
            dmg_bonus_note = f" {' '.join(dmg_bonus_parts)}" if dmg_bonus_parts else ""
            stun_note = f", STUNNED {target_stunned_turns}t" if target_stunned_turns > 0 else ""
            kill_note = " [DEFEATED]" if target_defeated else ""
            mechanics_line = (
                f"{robot['name']} {weapon_name} vs {target_name} (HD {hit_dice} [{hd_bracket}] vs AC {target_ac}: "
                f"rolled {raw_roll}{mod_note} vs {needed_roll}+) -> HIT for {damage} dmg ({damage_dice}: {rolled.rolls}{dmg_bonus_note}; "
                f"HP {target_hp} -> {target_new_hp}{screen_note}{stun_note}{kill_note})."
            )
            flavor_line = narrate_companion_attack(
                robot["name"],
                weapon_name,
                target_name,
                hit=True,
                damage=damage,
                target_defeated=target_defeated,
                stunned_turns=target_stunned_turns,
                flavor_kind=flavor_kind,
                rng=generator,
            )
    else:
        mechanics_line = (
            f"{robot['name']} {weapon_name} vs {target_name} (HD {hit_dice} [{hd_bracket}] vs AC {target_ac}: "
            f"rolled {raw_roll}{mod_note}, needed {needed_roll}+) -> MISS."
        )
        flavor_line = narrate_companion_attack(
            robot["name"],
            weapon_name,
            target_name,
            hit=False,
            damage=0,
            target_defeated=False,
            stunned_turns=0,
            flavor_kind=flavor_kind,
            rng=generator,
        )

    return {
        "acted": True,
        "action_kind": "attack",
        "target_index": resolved_target_index,
        "target_name": target_name,
        "weapon_name": weapon_name,
        "hit": hit,
        "damage": damage,
        "screen_absorbed": screen_absorbed,
        "target_new_energy_screen_hp": target_new_energy_screen_hp,
        "target_new_hp": target_new_hp,
        "target_defeated": target_defeated,
        "target_stunned_turns": target_stunned_turns,
        "explorer_healed": 0,
        "new_explorer_hp": explorer_hp,
        "medical_patch_used": medical_patch_used,
        "degradation_tier": degradation_tier,
        "sensor_targeting_bonus": sensor_bonus,
        "bond_to_hit_bonus": bond_to_hit_bonus,
        "bond_damage_bonus": bond_damage_bonus,
        "module_to_hit_bonus": module_to_hit_bonus,
        "module_damage_bonus": module_damage_bonus,
        "raw_roll": raw_roll,
        "needed_roll": needed_roll,
        "modified_roll": modified_roll,
        "immune_tag": immune_tag,
        "companion_robot": robot,
        "flavor_line": flavor_line,
        "mechanics_line": mechanics_line,
        "log": flavor_line,
        "summary": mechanics_line,
    }


def resolve_monster_attack_against_companion(
    data: GameData,
    *,
    comp_state: dict[str, Any],
    monster_index: int,
    monster_label: str,
    profile_hit_dice: int,
    spec: dict[str, Any],
    robot_pen: int,
    rng: random.Random,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], bool]:
    """Resolve a single monster attack directed at the active companion robot.

    Returns (updated_comp_state, attack_entry, narration_meta_entry, destroyed_now).
    Does not mutate the caller's `comp_state` dict.
    """
    updated = dict(comp_state)
    atk_name = str(spec.get("name") or "Attack")
    atk_type = str(spec.get("attack_type") or "melee").lower()
    flavor_kind = str(spec.get("flavor_kind") or "generic").lower()
    atk_dmg_dice = str(spec.get("damage_dice") or "0").strip()
    special_note = spec.get("special_note")

    comp_name = str(updated["name"])
    comp_ac = _clamp(int(updated["armor_class"]), 1, 10)
    robot_pen_note = f"-{robot_pen}" if robot_pen > 0 else ""

    if atk_type == "mental":
        mechanics_line = (
            f"{atk_name} vs {comp_name}: IMMUNE "
            "(Robotic chassis is immune to mental attacks; 0 dmg)."
        )
        line = (
            f"{monster_label}'s {atk_name} has NO EFFECT on {comp_name} "
            "(immune to mental attacks)."
        )
        attack_entry = {
            "monster_index": monster_index,
            "monster_label": monster_label,
            "target": "companion",
            "target_name": comp_name,
            "attack_name": atk_name,
            "attack_type": atk_type,
            "flavor_kind": "psychic",
            "attacker_hd": profile_hit_dice,
            "hd_bracket": None,
            "target_ac": comp_ac,
            "needed_roll": None,
            "raw_roll": None,
            "hit": False,
            "damage_dice": atk_dmg_dice,
            "damage_rolls": [],
            "raw_damage": 0,
            "carapace_halved": False,
            "armor_energy_absorbed": 0,
            "force_field_absorbed": 0,
            "absorption_absorbed": 0,
            "leeched_absorbed": 0,
            "reflected_damage": 0,
            "negated_by_light_wave": False,
            "damage": 0,
            "screen_absorbed": 0,
            "companion_immune": "mental",
            "companion_hp_after": updated["current_hp"],
            "companion_screen_after": updated["energy_screen_hp"],
            "companion_destroyed": False,
            "poison": None,
            "radiation": None,
            "special_note": special_note,
            "flavor_line": "",
            "mechanics_line": mechanics_line,
            "log_line": line,
        }
        meta_entry = {
            "is_companion": True,
            "companion_immunity": "mental",
            "companion_name": comp_name,
            "monster": monster_label,
            "attack_name": atk_name,
            "flavor_kind": "psychic",
            "hit": False,
            "damage": 0,
            "screen_absorbed": 0,
            "screen_left": updated["energy_screen_hp"],
            "hp_left": updated["current_hp"],
            "degraded_tier": 0,
            "destroyed": False,
            "poison_immune": False,
            "mechanics_line": mechanics_line,
            "log_line": line,
        }
        return updated, attack_entry, meta_entry, False

    m2 = resolve_physical_attack_m2(
        data,
        attacker_hd=profile_hit_dice,
        target_ac=comp_ac,
        rng=rng,
    )
    hd_bracket = m2["hd_bracket"]
    needed_roll = m2["needed_roll"]
    raw_roll = m2["raw_roll"]
    hit = (int(raw_roll) - robot_pen) >= int(needed_roll) if robot_pen > 0 else bool(m2["hit"])

    raw_damage = 0
    damage_rolls: list[int] = []
    screen_absorbed = 0
    hull_damage = 0
    degraded_tier = 0
    destroyed_now = False
    poison_immune = False
    radiation_immune = False

    if hit:
        if atk_dmg_dice not in ("0", "", "none", "special"):
            try:
                rolled = parse_and_roll(atk_dmg_dice, rng=rng)
                raw_damage = max(1, rolled.total)
                damage_rolls = list(rolled.rolls)
            except ValueError:
                raw_damage = 0

        screen_absorbed, new_screen_hp, new_hp, _ = _apply_energy_screen(
            raw_damage,
            int(updated["current_hp"]),
            int(updated["energy_screen_hp"]),
        )
        hull_damage = raw_damage - screen_absorbed
        updated["energy_screen_hp"] = new_screen_hp
        updated["current_hp"] = new_hp
        updated["hit_points"] = new_hp

        degraded_tier = compute_companion_degradation_tier(updated)

        if updated["current_hp"] <= 0:
            updated["current_hp"] = 0
            updated["hit_points"] = 0
            updated["energy_screen_hp"] = 0
            updated["status"] = "destroyed"
            updated["destroyed_at"] = int(time.time())
            destroyed_now = True

        extra_notes: list[str] = []
        if screen_absorbed > 0:
            extra_notes.append(
                f"{screen_absorbed} absorbed by Energy Screen ({updated['energy_screen_hp']} left)"
            )
        if degraded_tier > 0 and not destroyed_now:
            extra_notes.append(f"Degraded -{degraded_tier}")
        if destroyed_now:
            extra_notes.append("DESTROYED")

        if spec["poison_intensity"] is not None or spec["poison_random"]:
            poison_immune = True
            extra_notes.append("Poison IMMUNE (inorganic chassis)")
        if spec["radiation_intensity"] is not None or spec["radiation_random"]:
            radiation_immune = True
            extra_notes.append("Radiation Shielded (0 biological dmg)")

        notes_suffix = f" | {', '.join(extra_notes)}" if extra_notes else ""
        mechanics_line = (
            f"{atk_name} vs {comp_name} (HD {profile_hit_dice} [{hd_bracket}] vs AC {comp_ac}: "
            f"rolled {raw_roll}{robot_pen_note} vs {needed_roll}+) -> "
            f"{hull_damage} hull dmg ({atk_dmg_dice}; HP {updated['current_hp']}/{updated['max_hp']}"
            f"{notes_suffix})"
        )
        line = (
            f"{monster_label} HITS {comp_name} with {atk_name} for {raw_damage} damage "
            f"(Chassis HP {updated['current_hp']}/{updated['max_hp']}{notes_suffix})."
        )
    else:
        mechanics_line = (
            f"{atk_name} vs {comp_name} (HD {profile_hit_dice} [{hd_bracket}] vs AC {comp_ac}: "
            f"rolled {raw_roll}{robot_pen_note}, needed {needed_roll}+) -> MISS"
        )
        line = (
            f"{monster_label} MISSES {comp_name} with {atk_name} "
            f"(rolled {raw_roll}{robot_pen_note}, needed {needed_roll}+)."
        )

    attack_entry = {
        "monster_index": monster_index,
        "monster_label": monster_label,
        "target": "companion",
        "target_name": comp_name,
        "attack_name": atk_name,
        "attack_type": atk_type,
        "flavor_kind": flavor_kind,
        "attacker_hd": profile_hit_dice,
        "hd_bracket": hd_bracket,
        "target_ac": comp_ac,
        "needed_roll": needed_roll,
        "raw_roll": raw_roll,
        "hit": hit,
        "damage_dice": atk_dmg_dice,
        "damage_rolls": damage_rolls,
        "raw_damage": raw_damage,
        "carapace_halved": False,
        "armor_energy_absorbed": 0,
        "force_field_absorbed": 0,
        "absorption_absorbed": 0,
        "leeched_absorbed": 0,
        "reflected_damage": 0,
        "negated_by_light_wave": False,
        "damage": hull_damage,
        "screen_absorbed": screen_absorbed,
        "companion_hp_after": updated["current_hp"],
        "companion_screen_after": updated["energy_screen_hp"],
        "companion_degraded_tier": degraded_tier,
        "companion_destroyed": destroyed_now,
        "companion_immune": (
            "poison"
            if poison_immune
            else ("radiation" if radiation_immune else None)
        ),
        "poison": (
            {"outcome": "immune", "label": "Immune (Robotic Chassis)", "damage_total": 0, "is_death": False}
            if poison_immune
            else None
        ),
        "radiation": (
            {"outcome": "immune", "label": "Shielded (Robotic Chassis)", "damage_total": 0, "is_death": False}
            if radiation_immune
            else None
        ),
        "special_note": special_note,
        "flavor_line": "",
        "mechanics_line": mechanics_line,
        "log_line": line,
    }
    meta_entry = {
        "is_companion": True,
        "companion_immunity": None,
        "companion_name": comp_name,
        "monster": monster_label,
        "attack_name": atk_name,
        "flavor_kind": flavor_kind,
        "hit": hit,
        "damage": hull_damage,
        "screen_absorbed": screen_absorbed,
        "screen_left": updated["energy_screen_hp"],
        "hp_left": updated["current_hp"],
        "degraded_tier": degraded_tier,
        "destroyed": destroyed_now,
        "poison_immune": poison_immune,
        "mechanics_line": mechanics_line,
        "log_line": line,
    }
    return updated, attack_entry, meta_entry, destroyed_now


def narrate_companion_turn_entry(
    meta: dict[str, Any],
    *,
    rng: random.Random,
) -> tuple[str, str]:
    """Generate (flavor_line, tone) for a monster attack targeting the companion robot."""
    if meta.get("companion_immunity"):
        flavor_line = narrate_companion_immunity(
            meta["companion_name"],
            meta["monster"],
            meta["companion_immunity"],
            rng=rng,
        )
        return flavor_line, "info"
    if not meta["hit"]:
        flavor_line = narrate_monster_attack(
            monster=meta["monster"],
            attack_name=meta["attack_name"],
            flavor_kind=meta["flavor_kind"],
            target=meta["companion_name"],
            hit=False,
            rng=rng,
        )
        return flavor_line, "miss"

    flavor_line = narrate_companion_damaged(
        meta["companion_name"],
        meta["monster"],
        meta["attack_name"],
        meta["damage"],
        screen_absorbed=meta["screen_absorbed"],
        screen_left=meta["screen_left"],
        hp_left=meta["hp_left"],
        degraded_tier=meta["degraded_tier"],
        destroyed=meta["destroyed"],
        rng=rng,
    )
    if meta.get("poison_immune") and not meta["destroyed"]:
        imm_line = narrate_companion_immunity(
            meta["companion_name"],
            meta["monster"],
            "poison",
            rng=rng,
        )
        flavor_line = f"{flavor_line} {imm_line}"
    if meta["destroyed"]:
        tone = "danger"
    elif meta["screen_absorbed"] > 0 and meta["damage"] <= 0:
        tone = "info"
    else:
        tone = "warn"
    return flavor_line, tone
