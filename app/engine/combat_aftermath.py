"""Post-combat aftermath settlement, recovery states, rest turns, and combat item use."""

from __future__ import annotations

import random
from typing import Any

from app.engine.artifacts import parse_condition_from_notes, roll_salvage
from app.engine.characters import CharacterSheet, EquippedWeapon
from app.engine.combat_catalog import (
    get_artifact_combat_rule,
    get_common_gear_combat_rule,
)
from app.engine.combat_companion import _apply_energy_screen, _clamp
from app.engine.combat_flavor import (
    narrate_condition_event,
    narrate_inventory_use,
    narrate_paralysis_recovery,
    narrate_player_rest_turn,
)
from app.engine.data_store import GameData
from app.engine.dice import parse_and_roll, roll_dice
from app.engine.equipment import equip_inventory_item_on_character, heal_character
from app.engine.inventory_state import resolve_inventory_target
from app.engine.logistics import is_energy_cell_item
from app.engine.matrices import resolve_poison, resolve_radiation
from app.engine.solo_campaign import get_active_campaign_modifiers


def resolve_paralysis_recovery(
    character_name: str,
    character_cn: int,
    turns_remaining: int,
    melee_round: int = 1,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Roll a per-round Constitution recovery check (1d20 <= CN) for a paralyzed explorer."""
    generator = rng if rng is not None else random.Random()
    safe_cn = _clamp(character_cn, 3, 18)
    safe_turns = max(1, int(turns_remaining))
    safe_round = max(1, int(melee_round))
    actor = (character_name or "Explorer").strip() or "Explorer"

    roll = roll_dice(1, 20, rng=generator)
    next_turns = max(0, safe_turns - 1)
    recovered_by_roll = roll <= safe_cn
    recovered = recovered_by_roll or next_turns <= 0
    final_turns = 0 if recovered else next_turns

    if recovered_by_roll:
        mechanics_line = (
            f"Paralysis Recovery (R{safe_round}, 1d20 vs CN {safe_cn}): "
            f"rolled {roll} <= {safe_cn} -> RECOVERED! Explorer can act again."
        )
        log_line = f"{actor} breaks free from paralysis (rolled {roll} vs CN {safe_cn})!"
    elif recovered:
        mechanics_line = (
            f"Paralysis Recovery (R{safe_round}, 1d20 vs CN {safe_cn}): "
            f"rolled {roll} > {safe_cn}, venom duration expired -> RECOVERED!"
        )
        log_line = f"{actor}'s paralysis wears off as the venom fades (rolled {roll} vs CN {safe_cn})!"
    else:
        mechanics_line = (
            f"Paralysis Recovery (R{safe_round}, 1d20 vs CN {safe_cn}): "
            f"rolled {roll} > {safe_cn} -> STILL PARALYZED ({final_turns} turn(s) remaining; cannot attack)."
        )
        log_line = (
            f"{actor} remains paralyzed (rolled {roll} vs CN {safe_cn}; "
            f"{final_turns} turn(s) left, cannot attack)."
        )

    flavor_rng = random.Random(generator.getrandbits(32))
    flavor_line = narrate_paralysis_recovery(
        actor=actor,
        recovered=recovered,
        turns_remaining=final_turns,
        rng=flavor_rng,
    )

    return {
        "recovered": recovered,
        "recovered_by_roll": recovered_by_roll,
        "roll": roll,
        "constitution": safe_cn,
        "previous_turns": safe_turns,
        "turns_remaining": final_turns,
        "melee_round": safe_round,
        "flavor_line": flavor_line,
        "mechanics_line": mechanics_line,
        "log_line": log_line,
    }


def resolve_incapacitated_turn(
    character_name: str = "Explorer",
    turns_remaining: int = 1,
    melee_round: int = 1,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Advance one turn of Death Field / shock incapacitation and report recovery."""
    generator = rng if rng is not None else random.Random()
    prev_turns = max(1, int(turns_remaining))
    next_turns = max(0, prev_turns - 1)
    recovered = next_turns == 0
    safe_round = max(1, int(melee_round))
    actor = (character_name or "Explorer").strip() or "Explorer"

    event_kind = "incapacitated_recovered" if recovered else "incapacitated_turn"
    flavor_line = narrate_condition_event(
        event_kind=event_kind,
        actor=actor,
        turns=next_turns,
        rng=generator,
    )
    if recovered:
        mechanics_line = f"Incapacitation ended (R{safe_round}): {actor} recovers and can act again."
        log_line = f"{actor} recovers from incapacitation and rejoins the fight!"
    else:
        mechanics_line = (
            f"Incapacitated (R{safe_round}): {actor} cannot act ({next_turns} turn(s) remaining)."
        )
        log_line = f"{actor} remains incapacitated ({next_turns} turn(s) left)."

    return {
        "previous_turns": prev_turns,
        "turns_remaining": next_turns,
        "recovered": recovered,
        "melee_round": safe_round,
        "log": log_line,
        "summary": mechanics_line,
        "flavor_line": flavor_line,
        "mechanics_line": mechanics_line,
        "log_line": log_line,
    }


def _decrement_inventory_index(character: CharacterSheet, inventory_index: int) -> CharacterSheet:
    new_inv = []
    for idx, item in enumerate(character.inventory):
        if idx == inventory_index:
            remaining = item.quantity - 1
            if remaining > 0:
                new_inv.append(item.model_copy(update={"quantity": remaining}))
        else:
            new_inv.append(item)
    return character.model_copy(
        update={
            "inventory": new_inv,
            "inventory_revision": character.inventory_revision + 1,
        }
    )


def resolve_inventory_item_use(
    data: GameData,
    character: CharacterSheet,
    inventory_index: int | None = None,
    *,
    item_uid: str | None = None,
    expected_revision: int | None = None,
    target_ac: int = 10,
    target_hp: int = 10,
    target_cn: int = 10,
    melee_round: int = 1,
    ps_bonus: int = 0,
    dx_bonus: int = 0,
    target_immunities: list[str] | None = None,
    target_name: str = "the target",
    living_monsters: list[dict[str, Any]] | None = None,
    active_conditions: list[str] | None = None,
    target_energy_screen_hp: int = 0,
    current_combat_hp: int | None = None,
    check_malfunction: bool = False,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Use a combat-usable item from a character's inventory (throwables, medical items, devices, equip)."""
    from app.engine.combat import (
        get_usable_combat_inventory,
        resolve_player_weapon_attack,
    )

    resolved_idx = resolve_inventory_target(
        character,
        inventory_index=inventory_index,
        item_uid=item_uid,
        expected_revision=expected_revision,
    )

    usable_list = get_usable_combat_inventory(character, data)
    matched = next(
        (
            u
            for u in usable_list
            if u["inventory_index"] == resolved_idx
            or resolved_idx in (u.get("stacked_indices") or [])
        ),
        None,
    )
    if matched is None:
        raw_name = character.inventory[resolved_idx].name
        raise ValueError(f"Inventory item '{raw_name}' at index {resolved_idx} is not usable in combat.")

    generator = rng if rng is not None else random.Random()
    actor_name = character.name or "Character"
    inv_item = character.inventory[resolved_idx]
    usable_type = str(matched["usable_type"])
    action_type = str(matched.get("action_type", usable_type))
    display_name = str(matched["display_name"])
    catalog_id = str(matched["catalog_id"])
    safe_cn = _clamp(target_cn, 3, 18)
    safe_screen_hp = max(0, int(target_energy_screen_hp or 0))
    base_hp = (
        max(0, min(character.max_hp, int(current_combat_hp)))
        if current_combat_hp is not None
        else character.current_hp
    )

    condition_label, condition_chance = parse_condition_from_notes(inv_item.notes)
    mal_roll: int | None = None
    if check_malfunction and condition_chance is not None and condition_chance < 100:
        mal_roll = roll_dice(1, 100, rng=generator)
        if mal_roll > condition_chance:
            consumable_actions = {"throw", "throw_aoe", "heal", "cure", "buff"}
            if action_type in consumable_actions:
                updated_char = _decrement_inventory_index(character, resolved_idx)
                summary_detail = "Consumable dud expended."
            else:
                updated_char = character
                summary_detail = "Device fizzles for this turn (not destroyed)."

            mal_log = (
                f"{actor_name}'s {inv_item.name} ({condition_label}, {condition_chance}%) "
                f"sputters and malfunctions! (d100={mal_roll} > {condition_chance}%)"
            )
            mal_summary = (
                f"Malfunction ({condition_label}, {condition_chance}%): "
                f"d100={mal_roll} > {condition_chance}%. {summary_detail}"
            )
            recomputed_usable = get_usable_combat_inventory(updated_char, data)
            mal_payload = {
                "usable_type": usable_type,
                "action_type": action_type,
                "item_name": display_name,
                "inventory_name": matched["inventory_name"],
                "catalog_id": catalog_id,
                "malfunctioned": True,
                "malfunction_roll": mal_roll,
                "condition_chance": condition_chance,
                "condition_label": condition_label,
                "hit": False,
                "damage": 0,
                "screen_absorbed": 0,
                "target_new_energy_screen_hp": safe_screen_hp,
                "action_result": {
                    "malfunctioned": True,
                    "malfunction_roll": mal_roll,
                    "condition_chance": condition_chance,
                    "condition_label": condition_label,
                    "hit": False,
                    "damage": 0,
                },
                "affected_monsters": [],
                "target_stunned_turns": 0,
                "target_tear_gas_turns": 0,
                "cured_conditions": [],
                "buff_applied": {},
                "force_field_hp_gained": 0,
                "healed_hp": 0,
                "new_character_hp": base_hp,
                "new_combat_hp": base_hp,
                "current_hp": base_hp,
                "log": mal_log,
                "summary": mal_summary,
                "flavor_line": mal_log,
                "mechanics_line": mal_summary,
                "log_line": mal_log,
                "character": updated_char.model_dump(mode="json"),
                "usable_inventory": recomputed_usable,
            }
            return mal_payload, updated_char

    is_equip_path = usable_type in ("equip_weapon", "equip_armor") or (
        usable_type == "defensive_device" and catalog_id == "shield"
    )
    is_reload_path = usable_type in ("reload_cell", "reload_ammo")
    if is_equip_path:
        equip_subject = character
        if not inv_item.catalog_id and catalog_id:
            patched_inv = list(character.inventory)
            patched_inv[resolved_idx] = inv_item.model_copy(
                update={"catalog_id": catalog_id}
            )
            equip_subject = character.model_copy(update={"inventory": patched_inv})
        updated_char = character
    elif is_reload_path:
        equip_subject = character
        updated_char = character
    else:
        equip_subject = character
        updated_char = _decrement_inventory_index(character, resolved_idx)
    action_result: dict[str, Any] = {}
    affected_monsters: list[dict[str, Any]] = []
    screen_absorbed = 0
    target_new_energy_screen_hp = safe_screen_hp
    target_stunned_turns = 0
    target_tear_gas_turns = 0
    cured_conditions: list[str] = []
    buff_applied: dict[str, Any] = {}
    force_field_hp_gained = 0
    healed_hp = 0
    new_character_hp = base_hp

    rule = get_artifact_combat_rule(catalog_id) or get_common_gear_combat_rule(catalog_id)

    if usable_type == "throwable":
        is_special_payload = bool(
            rule
            and (
                rule.get("mutation_bomb")
                or int(rule.get("tear_gas_turns", 0)) > 0
                or int(rule.get("stun_turns", 0)) > 0
                or rule.get("poison_intensity") is not None
                or rule.get("poison_random")
                or rule.get("radiation_intensity") is not None
                or rule.get("negation_effect")
                or rule.get("instant_kill")
            )
        )
        is_aoe_rule = bool(
            rule
            and (
                rule.get("combat_role") == "throwable_aoe"
                or int(rule.get("aoe_max_targets", 1)) > 1
            )
        )

        if rule is not None and (is_special_payload or (is_aoe_rule and living_monsters)):
            max_targets = (
                4
                if rule.get("mutation_bomb")
                else max(1, int(rule.get("aoe_max_targets", 3)))
            )
            if living_monsters:
                targets = [
                    m
                    for m in living_monsters
                    if m.get("alive", True)
                    and int(m.get("current_hp", m.get("hp", m.get("max_hp", 1)))) > 0
                ][:max_targets]
            else:
                targets = [
                    {
                        "index": 1,
                        "current_hp": target_hp,
                        "energy_screen_hp": safe_screen_hp,
                        "alive": True,
                    }
                ]

            total_aoe_dmg = 0
            total_aoe_screen_abs = 0
            all_rolls: list[int] = []
            for idx, m in enumerate(targets, start=1):
                m_idx = int(m.get("index", idx))
                m_hp = int(m.get("current_hp", m.get("hp", m.get("max_hp", 10))))
                m_screen = max(0, int(m.get("energy_screen_hp", 0) or 0))
                m_dmg = 0
                m_stun = 0
                m_tg = 0
                m_killed = False

                if rule.get("mutation_bomb"):
                    mut_roll = parse_and_roll("2d6", rng=generator)
                    m_dmg = max(1, mut_roll.total)
                    all_rolls.extend(mut_roll.rolls)
                    m_stun = 2
                else:
                    if rule.get("instant_kill"):
                        if rule.get("damage_dice"):
                            d_roll = parse_and_roll(str(rule["damage_dice"]), rng=generator)
                            m_dmg = max(1, d_roll.total)
                            all_rolls.extend(d_roll.rolls)
                        else:
                            m_dmg = m_hp if m_screen == 0 else 0
                        m_killed = True
                    elif rule.get("damage_dice"):
                        d_roll = parse_and_roll(str(rule["damage_dice"]), rng=generator)
                        m_dmg = max(1, d_roll.total)
                        all_rolls.extend(d_roll.rolls)

                    if rule.get("poison_intensity") is not None or rule.get("poison_random"):
                        p_int = (
                            int(rule["poison_intensity"])
                            if rule.get("poison_intensity") is not None
                            else roll_dice(3, 6, rng=generator)
                        )
                        p_res = resolve_poison(data, intensity=p_int, constitution=safe_cn, rng=generator)
                        if p_res.get("is_death"):
                            m_dmg = m_hp
                            m_killed = True
                        elif p_res.get("damage_total"):
                            m_dmg += int(p_res["damage_total"])
                            all_rolls.extend(p_res.get("damage_rolls", []))

                    if rule.get("radiation_intensity") is not None:
                        r_int = int(rule["radiation_intensity"])
                        r_res = resolve_radiation(
                            data,
                            intensity=r_int,
                            constitution=safe_cn,
                            roll_mutation_on_m=False,
                            rng=generator,
                        )
                        if r_res.get("is_death"):
                            m_dmg = m_hp
                            m_killed = True
                        elif r_res.get("damage_total"):
                            m_dmg += int(r_res["damage_total"])
                            all_rolls.extend(r_res.get("damage_rolls", []))

                    m_stun = int(rule.get("stun_turns", 0))
                    if rule.get("negation_effect") and m_stun == 0:
                        m_stun = 2
                    m_tg = int(rule.get("tear_gas_turns", 0))

                if rule.get("negation_effect") and m_screen > 0 and m_dmg == 0 and not m_killed:
                    m_scr_abs = m_screen - (m_screen // 2)
                    m_new_scr = m_screen // 2
                    m_new_hp = m_hp
                    m_defeated = m_new_hp <= 0
                else:
                    m_scr_abs, m_new_scr, m_new_hp, m_defeated = _apply_energy_screen(
                        m_dmg, m_hp, m_screen, instant_kill=m_killed
                    )
                total_aoe_dmg += m_dmg
                total_aoe_screen_abs += m_scr_abs
                target_stunned_turns = max(target_stunned_turns, m_stun)
                target_tear_gas_turns = max(target_tear_gas_turns, m_tg)
                affected_monsters.append(
                    {
                        "index": m_idx,
                        "new_hp": m_new_hp,
                        "damage": m_dmg,
                        "screen_absorbed": m_scr_abs,
                        "new_energy_screen_hp": m_new_scr,
                        "defeated": m_defeated,
                        "stunned_turns": m_stun,
                        "tear_gas_turns": m_tg,
                    }
                )

            primary_new_hp = affected_monsters[0]["new_hp"] if affected_monsters else target_hp
            primary_defeated = all(a["defeated"] for a in affected_monsters) if affected_monsters else False
            screen_absorbed = total_aoe_screen_abs
            target_new_energy_screen_hp = (
                affected_monsters[0]["new_energy_screen_hp"] if affected_monsters else safe_screen_hp
            )
            effects_desc: list[str] = []
            if total_aoe_dmg > 0:
                effects_desc.append(f"{total_aoe_dmg} total dmg")
            if screen_absorbed > 0:
                effects_desc.append(f"{screen_absorbed} absorbed by Energy Screen")
            if target_stunned_turns > 0:
                effects_desc.append(f"stuns {target_stunned_turns} turn(s)")
            if target_tear_gas_turns > 0:
                effects_desc.append(f"tear gas -2 aim ({target_tear_gas_turns} turns)")
            if rule.get("negation_effect"):
                effects_desc.append("EMP/negation pulse")
            eff_str = ", ".join(effects_desc) or rule["summary"]

            action_result = {
                "weapon_id": catalog_id,
                "weapon_name": display_name,
                "hit": True,
                "damage": total_aoe_dmg,
                "screen_absorbed": screen_absorbed,
                "target_new_energy_screen_hp": target_new_energy_screen_hp,
                "damage_rolls": all_rolls,
                "new_target_hp": primary_new_hp,
                "target_defeated": primary_defeated,
                "affected_monsters": affected_monsters,
                "target_stunned_turns": target_stunned_turns,
                "target_tear_gas_turns": target_tear_gas_turns,
            }
            flavor_rng = random.Random(generator.getrandbits(32))
            narr_type = (
                "mutation_bomb"
                if rule.get("mutation_bomb")
                else ("aoe_bomb" if max_targets > 1 else "throwable")
            )
            flavor_line = narrate_inventory_use(
                actor=actor_name,
                item_name=display_name,
                usable_type=narr_type,
                target=target_name,
                rng=flavor_rng,
            )
            mechanics_line = f"{display_name} affects {len(affected_monsters)} foe(s): {eff_str}."
            log_line = f"{actor_name} throws {display_name} -> {mechanics_line}"
        else:
            weapon_dict = matched["weapon"]
            if not weapon_dict:
                raise ValueError(f"Throwable item '{display_name}' lacks weapon definition.")
            throw_weapon = EquippedWeapon.model_validate(weapon_dict)
            action_result = resolve_player_weapon_attack(
                data,
                character=character,
                weapon=throw_weapon,
                target_ac=target_ac,
                target_hp=target_hp,
                melee_round=melee_round,
                ps_bonus=ps_bonus,
                dx_bonus=dx_bonus,
                target_immunities=target_immunities,
                target_name=target_name,
                target_cn=safe_cn,
                target_energy_screen_hp=safe_screen_hp,
                rng=generator,
            )
            screen_absorbed = int(action_result.get("screen_absorbed", 0))
            target_new_energy_screen_hp = int(action_result.get("target_new_energy_screen_hp", safe_screen_hp))
            target_stunned_turns = int(action_result.get("target_stunned_turns", 0))
            flavor_line = action_result["flavor_line"]
            mechanics_line = action_result["mechanics_line"]
            log_line = action_result["log_line"]

    elif usable_type == "medi_kit":
        healing_subject = character.model_copy(update={"current_hp": base_hp})
        action_result = heal_character(
            healing_subject, mode="medi_kit", rng=generator, referee_override=True
        )
        healed_hp = int(action_result["healed"])
        new_character_hp = int(action_result["current_hp"])
        updated_char = updated_char.model_copy(update={"current_hp": new_character_hp})
        flavor_rng = random.Random(generator.getrandbits(32))
        flavor_line = narrate_inventory_use(
            actor=actor_name,
            item_name=display_name,
            usable_type="medi_kit",
            healed=healed_hp,
            rng=flavor_rng,
        )
        mechanics_line = str(action_result["note"])
        log_line = f"{actor_name} uses {display_name} from pack -> {mechanics_line}"

    elif usable_type == "medical_heal":
        heal_expr = str(rule.get("heal_dice") or "1d10") if rule else "1d10"
        rolled = parse_and_roll(heal_expr, rng=generator)
        new_character_hp = min(character.max_hp, base_hp + rolled.total)
        healed_hp = min(character.max_hp - base_hp, rolled.total)
        updated_char = updated_char.model_copy(update={"current_hp": new_character_hp})
        action_result = {
            "mode": catalog_id,
            "heal_dice": heal_expr,
            "rolls": list(rolled.rolls),
            "rolled_total": rolled.total,
            "healed": healed_hp,
            "previous_hp": base_hp,
            "current_hp": new_character_hp,
            "max_hp": character.max_hp,
        }
        flavor_rng = random.Random(generator.getrandbits(32))
        narr_key = "accelera_dose" if "accelera" in catalog_id else "medi_kit"
        flavor_line = narrate_inventory_use(
            actor=actor_name,
            item_name=display_name,
            usable_type=narr_key,
            healed=healed_hp,
            rng=flavor_rng,
        )
        mechanics_line = (
            f"{display_name} ({heal_expr} {list(rolled.rolls)} = {rolled.total}): "
            f"healed +{healed_hp} HP ({base_hp} -> {new_character_hp}/{character.max_hp})."
        )
        log_line = f"{actor_name} uses {display_name} from pack -> {mechanics_line}"

    elif usable_type == "stim_dose":
        action_result = heal_character(
            character, mode="stim_dose", rng=generator, referee_override=True
        )
        buff_applied = {
            "ps_bonus": int(action_result.get("ps_bonus", 3)),
            "dx_bonus": int(action_result.get("dx_bonus", 1)),
        }
        flavor_rng = random.Random(generator.getrandbits(32))
        flavor_line = narrate_inventory_use(
            actor=actor_name,
            item_name=display_name,
            usable_type="stim_dose",
            rng=flavor_rng,
        )
        mechanics_line = str(action_result["note"])
        log_line = f"{actor_name} injects {display_name} from pack -> {mechanics_line}"

    elif usable_type == "medical_cure":
        cured_conditions = list(rule.get("cures_conditions", [])) if rule else []
        if rule and rule.get("radiation_immune"):
            buff_applied["anti_radiation"] = True
        action_result = {
            "catalog_id": catalog_id,
            "cured_conditions": cured_conditions,
            "buff_applied": dict(buff_applied),
            "active_conditions_before": list(active_conditions or []),
        }
        flavor_rng = random.Random(generator.getrandbits(32))
        narr_key = "anti_radiation_serum" if "radiation" in catalog_id else "cur_in_dose"
        flavor_line = narrate_inventory_use(
            actor=actor_name,
            item_name=display_name,
            usable_type=narr_key,
            rng=flavor_rng,
        )
        parts: list[str] = []
        if cured_conditions:
            parts.append(f"cures {', '.join(cured_conditions)}")
        if buff_applied.get("anti_radiation"):
            parts.append("grants radiation immunity")
        mechanics_line = f"{display_name}: {'; '.join(parts) or 'conditions cleared'}."
        log_line = f"{actor_name} uses {display_name} from pack -> {mechanics_line}"

    elif usable_type == "medical_buff":
        if rule:
            if int(rule.get("damage_reduction", 0)) > 0:
                buff_applied["pain_reducer"] = True
                buff_applied["damage_reduction"] = int(rule["damage_reduction"])
            if int(rule.get("ms_bonus", 0)) > 0:
                buff_applied["mind_booster"] = True
                buff_applied["ms_bonus"] = int(rule["ms_bonus"])
            if int(rule.get("ps_bonus", 0)) > 0:
                buff_applied["ps_bonus"] = int(rule["ps_bonus"])
            if int(rule.get("dx_bonus", 0)) > 0:
                buff_applied["dx_bonus"] = int(rule["dx_bonus"])
            if rule.get("radiation_immune"):
                buff_applied["anti_radiation"] = True
        action_result = {
            "catalog_id": catalog_id,
            "buff_applied": dict(buff_applied),
        }
        flavor_rng = random.Random(generator.getrandbits(32))
        if "pain" in catalog_id:
            narr_key = "pain_reducer"
        elif "mind" in catalog_id:
            narr_key = "mind_booster"
        else:
            narr_key = "stim_dose"
        flavor_line = narrate_inventory_use(
            actor=actor_name,
            item_name=display_name,
            usable_type=narr_key,
            rng=flavor_rng,
        )
        mechanics_line = f"{display_name} activated: {rule['summary'] if rule else buff_applied}."
        log_line = f"{actor_name} uses {display_name} from pack -> {mechanics_line}"

    elif usable_type == "defensive_device":
        if rule and rule.get("barrier_dice"):
            b_roll = parse_and_roll(str(rule["barrier_dice"]), rng=generator)
            force_field_hp_gained = b_roll.total
            action_result = {
                "catalog_id": catalog_id,
                "barrier_dice": rule["barrier_dice"],
                "rolls": list(b_roll.rolls),
                "force_field_hp_gained": force_field_hp_gained,
            }
            flavor_rng = random.Random(generator.getrandbits(32))
            flavor_line = narrate_inventory_use(
                actor=actor_name,
                item_name=display_name,
                usable_type="portent",
                rng=flavor_rng,
            )
            mechanics_line = (
                f"{display_name} projects a {force_field_hp_gained} HP Force Field "
                f"({rule['barrier_dice']}: {list(b_roll.rolls)})."
            )
            log_line = f"{actor_name} activates {display_name} -> {mechanics_line}"
        elif rule and float(rule.get("energy_damage_reduction", 0.0)) > 0.0:
            buff_applied = {
                "energy_cloak": True,
                "energy_damage_reduction": float(rule["energy_damage_reduction"]),
            }
            action_result = {
                "catalog_id": catalog_id,
                "buff_applied": dict(buff_applied),
            }
            flavor_rng = random.Random(generator.getrandbits(32))
            flavor_line = narrate_inventory_use(
                actor=actor_name,
                item_name=display_name,
                usable_type="energy_cloak",
                rng=flavor_rng,
            )
            mechanics_line = f"{display_name} activated: halves incoming energy/laser/radiation damage."
            log_line = f"{actor_name} activates {display_name} -> {mechanics_line}"
        elif catalog_id == "shield":
            equip_res, updated_char = equip_inventory_item_on_character(
                equip_subject,
                data,
                inventory_index=resolved_idx,
            )
            stowed_prev = equip_res.get("stowed_previous")
            action_result = {
                "action": "equip_shield",
                "equipped_shield": updated_char.equipped_shield,
                "armor_class": updated_char.armor_class,
                "stowed_previous": stowed_prev,
            }
            flavor_line = narrate_inventory_use(
                actor=actor_name,
                item_name=display_name,
                usable_type="equip_armor",
                rng=generator,
            )
            stowed_suffix = f" (stowed {stowed_prev})" if stowed_prev else ""
            mechanics_line = f"Equipped Shield -> Effective AC {updated_char.armor_class}{stowed_suffix}."
            log_line = f"{actor_name} readies {display_name} from pack (AC {updated_char.armor_class}){stowed_suffix}."
        else:
            action_result = {"catalog_id": catalog_id}
            flavor_line = narrate_inventory_use(
                actor=actor_name,
                item_name=display_name,
                usable_type="equip_armor",
                rng=generator,
            )
            mechanics_line = f"Activated {display_name}."
            log_line = f"{actor_name} activates {display_name}."

    elif usable_type == "equip_weapon":
        equip_res, updated_char = equip_inventory_item_on_character(
            equip_subject,
            data,
            inventory_index=resolved_idx,
        )
        stowed_prev = equip_res.get("stowed_previous")
        equipped_w = next(
            (w for w in updated_char.equipped_weapons if w.id == catalog_id),
            None,
        )
        action_result = {
            "action": "equip_weapon",
            "catalog_id": catalog_id,
            "equipped_weapon": equipped_w.model_dump(mode="json") if equipped_w else None,
            "stowed_previous": stowed_prev,
        }
        flavor_line = narrate_inventory_use(
            actor=actor_name,
            item_name=display_name,
            usable_type="equip_weapon",
            rng=generator,
        )
        stowed_suffix = f" (stowed {stowed_prev})" if stowed_prev else ""
        mechanics_line = f"Equipped {display_name} ({matched['summary']}){stowed_suffix}."
        log_line = f"{actor_name} quick-equips {display_name} from pack ({matched['summary']}){stowed_suffix}."

    elif usable_type == "equip_armor":
        equip_res, updated_char = equip_inventory_item_on_character(
            equip_subject,
            data,
            inventory_index=resolved_idx,
        )
        stowed_prev = equip_res.get("stowed_previous")
        action_result = {
            "action": "equip_armor",
            "catalog_id": catalog_id,
            "equipped_armor": (
                updated_char.equipped_armor.model_dump(mode="json")
                if updated_char.equipped_armor is not None
                else None
            ),
            "armor_class": updated_char.armor_class,
            "stowed_previous": stowed_prev,
        }
        flavor_line = narrate_inventory_use(
            actor=actor_name,
            item_name=display_name,
            usable_type="equip_armor",
            rng=generator,
        )
        stowed_suffix = f" (stowed {stowed_prev})" if stowed_prev else ""
        mechanics_line = f"Equipped {display_name} -> Effective AC {updated_char.armor_class}{stowed_suffix}."
        log_line = f"{actor_name} quick-equips {display_name} from pack (AC {updated_char.armor_class}){stowed_suffix}."

    elif usable_type in ("reload_cell", "reload_ammo"):
        expect_cell = usable_type == "reload_cell"
        target_w_idx = next(
            (
                i
                for i, w in enumerate(character.equipped_weapons)
                if bool(w.is_powered) == expect_cell
                and w.max_shots is not None
                and int(w.max_shots) > 0
                and w.shots_remaining is not None
                and int(w.shots_remaining) < int(w.max_shots)
            ),
            None,
        )
        if target_w_idx is None:
            kind_label = "powered" if expect_cell else "unpowered"
            raise ValueError(f"No depleted {kind_label} equipped weapon available to reload.")
        target_w = character.equipped_weapons[target_w_idx]
        shots_before = int(target_w.shots_remaining or 0)
        max_shots = int(target_w.max_shots or 0)
        _, reusable_cell = is_energy_cell_item(inv_item.name) if expect_cell else (False, False)
        if reusable_cell:
            consumed_item = None
            updated_char = character.model_copy(
                update={"inventory_revision": int(character.inventory_revision) + 1}
            )
        else:
            consumed_item = inv_item.name
            updated_char = _decrement_inventory_index(character, resolved_idx)
        new_weapons = list(updated_char.equipped_weapons)
        new_weapons[target_w_idx] = target_w.model_copy(update={"shots_remaining": max_shots})
        updated_char = updated_char.model_copy(update={"equipped_weapons": new_weapons})
        action_result = {
            "reloaded": True,
            "target_kind": "weapon",
            "target_name": target_w.name,
            "weapon_uid": target_w.item_uid,
            "weapon_id": target_w.id,
            "consumed_item": consumed_item,
            "reusable_cell": reusable_cell,
            "shots_before": shots_before,
            "shots_after": max_shots,
            "max_shots": max_shots,
        }
        if reusable_cell:
            mechanics_line = (
                f"Recharged {target_w.name} ({shots_before}/{max_shots} -> {max_shots}/{max_shots}) "
                f"using reusable {display_name} (not consumed)."
            )
        else:
            mechanics_line = (
                f"Reloaded {target_w.name} ({shots_before}/{max_shots} -> {max_shots}/{max_shots}) "
                f"consuming 1x {display_name}."
            )
        flavor_line = f"{actor_name} swaps in {display_name}, bringing {target_w.name} back to full readiness!"
        log_line = f"{actor_name} uses {display_name} -> {mechanics_line}"

    else:
        raise ValueError(f"Unsupported usable_type '{usable_type}'.")

    recomputed_usable = get_usable_combat_inventory(updated_char, data)
    payload = {
        "usable_type": usable_type,
        "action_type": action_type,
        "item_name": display_name,
        "inventory_name": matched["inventory_name"],
        "catalog_id": catalog_id,
        "malfunctioned": False,
        "malfunction_roll": mal_roll,
        "condition_label": condition_label,
        "condition_chance": condition_chance,
        "action_result": action_result,
        "screen_absorbed": screen_absorbed,
        "target_new_energy_screen_hp": target_new_energy_screen_hp,
        "affected_monsters": affected_monsters,
        "target_stunned_turns": target_stunned_turns,
        "target_tear_gas_turns": target_tear_gas_turns,
        "cured_conditions": cured_conditions,
        "buff_applied": buff_applied,
        "force_field_hp_gained": force_field_hp_gained,
        "healed_hp": healed_hp,
        "new_character_hp": new_character_hp,
        "new_combat_hp": new_character_hp,
        "current_hp": new_character_hp,
        "flavor_line": flavor_line,
        "mechanics_line": mechanics_line,
        "log_line": log_line,
        "character": updated_char.model_dump(mode="json"),
        "usable_inventory": recomputed_usable,
    }
    if action_result.get("reloaded"):
        payload["reloaded"] = True
        payload["reusable_cell"] = bool(action_result.get("reusable_cell", False))
        payload["consumed_item"] = action_result.get("consumed_item")
        payload["shots_before"] = action_result.get("shots_before")
        payload["shots_after"] = action_result.get("shots_after")
        payload["max_shots"] = action_result.get("max_shots")
    return payload, updated_char


def resolve_player_rest_turn(
    data: GameData,
    *,
    character_name: str = "Explorer",
    melee_round: int = 1,
    fatigue_round: int = 1,
    weapon: EquippedWeapon | None = None,
    physical_strength: int = 10,
    mental_physical_double: bool = False,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Resolve a 1978 Catch Breath / Rest turn: lessen weapon fatigue by 1 and take a +1 AC guard."""
    from app.engine.combat import compute_weapon_fatigue_penalty

    generator = rng if rng is not None else random.Random()
    safe_round = max(1, int(melee_round or 1))
    prev_fatigue_round = max(1, int(fatigue_round or 1))
    new_fatigue_round = max(1, prev_fatigue_round - 1)
    ac_guard_bonus = 1

    fatigue_before = 0
    fatigue_after = 0
    weapon_name: str | None = None
    effective_wc_after: int | None = None

    if weapon is not None:
        weapon_name = weapon.name
        fatigue_before = compute_weapon_fatigue_penalty(
            data,
            weapon=weapon,
            melee_round=prev_fatigue_round,
            physical_strength=physical_strength,
            ignore_fatigue=mental_physical_double,
        )
        fatigue_after = compute_weapon_fatigue_penalty(
            data,
            weapon=weapon,
            melee_round=new_fatigue_round,
            physical_strength=physical_strength,
            ignore_fatigue=mental_physical_double,
        )
        effective_wc_after = max(0, int(weapon.weapon_class) - fatigue_after)

    flavor_line = narrate_player_rest_turn(
        character_name=character_name,
        weapon_name=weapon_name,
        fatigue_before=fatigue_before,
        fatigue_after=fatigue_after,
        rng=generator,
    )

    if weapon_name and fatigue_before > 0:
        mechanics_line = (
            f"Catch Breath (1978 p.21): {weapon_name} fatigue {fatigue_before} -> {fatigue_after} "
            f"(WC {effective_wc_after}) · Defensive guard (+{ac_guard_bonus} AC this round)"
        )
        summary = (
            f"{character_name} catches their breath: {weapon_name} fatigue reduced to -{fatigue_after} "
            f"(WC {effective_wc_after}) and +{ac_guard_bonus} AC defensive guard."
        )
    else:
        mechanics_line = (
            f"Hold & Guard: skipped attack · Defensive guard (+{ac_guard_bonus} AC this round)"
        )
        summary = f"{character_name} holds position in a defensive guard (+{ac_guard_bonus} AC this round)."

    return {
        "rested": True,
        "melee_round": safe_round,
        "previous_fatigue_round": prev_fatigue_round,
        "new_fatigue_round": new_fatigue_round,
        "fatigue_before": fatigue_before,
        "fatigue_after": fatigue_after,
        "weapon_name": weapon_name,
        "effective_weapon_class_after": effective_wc_after,
        "ac_guard_bonus": ac_guard_bonus,
        "flavor_line": flavor_line,
        "mechanics_line": mechanics_line,
        "log": summary,
        "log_line": summary,
        "summary": summary,
    }


def resolve_combat_aftermath(
    data: GameData,
    defeated_max_hps: list[int],
    roll_salvage_loot: bool = True,
    rng: random.Random | None = None,
    character: CharacterSheet | None = None,
) -> dict[str, Any]:
    """Award 1978 Gamma World XP (sum of defeated monster max HP, scaled by campaign) and optional salvage."""
    generator = rng if rng is not None else random.Random()
    cleaned_hps = [max(0, int(hp)) for hp in defeated_max_hps]
    base_xp = sum(cleaned_hps)
    xp_mult = (
        float(get_active_campaign_modifiers(character)["xp_mult"])
        if character is not None
        else 1.0
    )
    xp_awarded = round(base_xp * xp_mult) if xp_mult != 1.0 else base_xp
    xp_note = f" (×{xp_mult:.2f} campaign XP)" if xp_mult != 1.0 else ""
    salvage = roll_salvage(rng=generator, data=data) if roll_salvage_loot else None

    if salvage:
        matched = salvage.get("matched_item")
        cond = salvage["condition"]["condition"]
        if matched:
            chart_label = matched.get("chart") or "A"
            salvage_summary = (
                f" Salvage (d100={salvage['roll']}): Unidentified Ancient Relic "
                f"(Chart {chart_label}, Condition: {cond}) — examine in Artifact Lab to identify."
            )
        else:
            salvage_summary = f" Salvage (d100={salvage['roll']}): {salvage['description']} ({cond})."
    else:
        salvage_summary = ""

    return {
        "defeated_count": len(cleaned_hps),
        "defeated_max_hps": cleaned_hps,
        "xp_awarded": xp_awarded,
        "xp_mult": xp_mult,
        "salvage": salvage,
        "log_line": f"Combat victory! Earned {xp_awarded} XP{xp_note} from {len(cleaned_hps)} defeated foe(s).{salvage_summary}",
    }
