"""Gamma World 1st Edition Combat Arena engine."""

from __future__ import annotations

import random
import re
from typing import Any

from app.engine.artifacts import roll_salvage
from app.engine.characters import CharacterSheet, EquippedWeapon
from app.engine.creatures import get_creature, roll_creature_encounter
from app.engine.data_store import GameData
from app.engine.dice import parse_and_roll, roll_dice, roll_individual
from app.engine.matrices import (
    resolve_mental_attack,
    resolve_physical_attack_m1,
    resolve_physical_attack_m2,
    resolve_poison,
    resolve_radiation,
)

_LEADING_INT_RE = re.compile(r"^\s*(\d+)")
_FIXED_HP_RE = re.compile(r"^\s*(\d+)\s*(?:hit\s*points?|hp)\b", re.IGNORECASE)
_DAMAGE_DICE_EXPLICIT_RE = re.compile(
    r"\b(\d+d\d+(?:\s*[+-]\s*\d+)?)\s*(?:points?\s+of\s+)?(?:damage|hp|hit\s*points?)\b",
    re.IGNORECASE,
)
_DICE_PAREN_DAMAGE_RE = re.compile(
    r"\b\d+\s+dice\s*\((\d+d\d+)\)\s*(?:of\s+)?damage\b",
    re.IGNORECASE,
)
_GENERIC_DICE_RE = re.compile(r"\b(\d+d\d+(?:\s*[+-]\s*\d+)?)\b", re.IGNORECASE)
_MS_RE = re.compile(r"mental\s+strength(?:\s+of)?\s+(\d+)(?!\s*[-–]\s*\d+)", re.IGNORECASE)

_POISON_INTENSITY_RE = re.compile(
    r"(?:poison\s+(?:attack|claws|spines|scales|bite|sting|spit|gas|darts?)\b[^.]{0,45}?\bintensity\s+(\d+))"
    r"|(?:\bintensity\s+(\d+)\s+poison\b)",
    re.IGNORECASE,
)
_POISON_RANDOM_RE = re.compile(
    r"poison\s+(?:attack|claws|spines|scales|bite|sting|spit|gas)[^.]{0,40}random\s+intensity",
    re.IGNORECASE,
)
_RADIATION_INTENSITY_RE = re.compile(
    r"(?:radiation\s+(?:attack|beam|blast|emission|pulse|ray)\b[^.]{0,45}?\bintensity\s+(\d+))"
    r"|(?:\bintensity\s+(\d+)\s+radiation\b)",
    re.IGNORECASE,
)
_RADIATION_RANDOM_RE = re.compile(
    r"radiation[^.]{0,40}random\s+intensity|emits?\s+[^.]{0,30}radiation",
    re.IGNORECASE,
)

_DAMAGING_MENTAL_KEYWORDS: tuple[str, ...] = (
    "mental blast",
    "cryokinesis",
    "pyrokinesis",
    "death field",
    "life leech",
    "molecular disruption",
    "multiple damage",
    "sonic blast",
    "sonic attack",
    "energy blast",
    "telekinesis",
    "telekinetic arm",
    "de-evolution",
    "hostility field",
    "force field",
    "light wave",
    "weather manipulation",
)


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


def _parse_leading_int(text: Any, default: int) -> int:
    match = _LEADING_INT_RE.match(str(text or ""))
    return int(match.group(1)) if match else default


def _parse_creature_hd(hd_expr: Any) -> int:
    raw = str(hd_expr or "").strip()
    fixed = _FIXED_HP_RE.match(raw)
    if fixed:
        # Androids use fixed HP (40, 50, 75); map to Matrix II HD bracket (8, 10, 15).
        return max(1, int(fixed.group(1)) // 5)
    return max(1, _parse_leading_int(raw, 1))


def parse_creature_combat_profile(creature: dict[str, Any]) -> dict[str, Any]:
    """Extract combat AC, HD, attack damage dice, Mental Strength, and hazard triggers."""
    stats = creature.get("stats", {})
    armor_class = _clamp(_parse_leading_int(stats.get("armor_class"), 10), 1, 10)
    hit_dice = _parse_creature_hd(stats.get("hit_dice"))

    ability_chunks: list[str] = []
    for ability in creature.get("special_abilities", []):
        ability_chunks.append(
            f"{ability.get('name', '')}: {ability.get('description', '')}"
        )
    full_text = " ".join([str(creature.get("description", "")), *ability_chunks])

    # Extract attack damage dice (prefer explicit damage mentions, skip intensity rolls)
    damage_dice: str | None = None
    paren_match = _DICE_PAREN_DAMAGE_RE.search(full_text)
    if paren_match:
        damage_dice = paren_match.group(1).replace(" ", "")
    else:
        explicit_match = _DAMAGE_DICE_EXPLICIT_RE.search(full_text)
        if explicit_match:
            damage_dice = explicit_match.group(1).replace(" ", "")
        else:
            for match in _GENERIC_DICE_RE.finditer(full_text):
                start = max(0, match.start() - 25)
                context = full_text[start : match.start()].lower()
                if "intensity" in context:
                    continue
                damage_dice = match.group(1).replace(" ", "")
                break
    if not damage_dice:
        damage_dice = "1d6"

    # Extract Mental Strength (default 10)
    ms_match = _MS_RE.search(full_text)
    mental_strength = _clamp(int(ms_match.group(1)), 3, 18) if ms_match else 10

    # Extract Poison attack intensity (ignore poison resistance/immunity)
    poison_intensity: int | None = None
    poison_random = False
    p_match = _POISON_INTENSITY_RE.search(full_text)
    if p_match:
        raw_p = p_match.group(1) or p_match.group(2)
        if raw_p:
            poison_intensity = _clamp(int(raw_p), 3, 18)
    elif _POISON_RANDOM_RE.search(full_text):
        poison_random = True

    # Extract Radiation attack intensity (ignore radiation resistance/detection)
    radiation_intensity: int | None = None
    radiation_random = False
    r_match = _RADIATION_INTENSITY_RE.search(full_text)
    if r_match:
        raw_r = r_match.group(1) or r_match.group(2)
        if raw_r:
            radiation_intensity = _clamp(int(raw_r), 3, 18)
    elif _RADIATION_RANDOM_RE.search(full_text):
        # Verify it's not merely describing resistance/detection
        lowered = full_text.lower()
        if "radiation" in lowered and not (
            "radiation resistance" in lowered
            and "random intensity" not in lowered
            and "emits" not in lowered
        ):
            radiation_random = True

    hazards: list[str] = []
    if poison_intensity is not None:
        hazards.append(f"Poison (Intensity {poison_intensity})")
    elif poison_random:
        hazards.append("Poison (Random Intensity 3d6)")
    if radiation_intensity is not None:
        hazards.append(f"Radiation (Intensity {radiation_intensity})")
    elif radiation_random:
        hazards.append("Radiation (Random Intensity 3d6)")

    return {
        "armor_class": armor_class,
        "hit_dice": hit_dice,
        "damage_dice": damage_dice,
        "mental_strength": mental_strength,
        "poison_intensity": poison_intensity,
        "poison_random": poison_random,
        "radiation_intensity": radiation_intensity,
        "radiation_random": radiation_random,
        "hazards": hazards,
        "attacks_summary": (
            f"HD {hit_dice} (Matrix II), {damage_dice} damage"
            + (f" + {', '.join(hazards)}" if hazards else "")
        ),
    }


def start_combat(
    data: GameData,
    creature_slug: str,
    character: CharacterSheet | None = None,
    wild: bool = False,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Initialize a Gamma World 1E Combat Arena encounter."""
    creature = get_creature(data, creature_slug)
    if creature is None:
        raise ValueError(f"Creature '{creature_slug}' not found")

    generator = rng if rng is not None else random.Random()
    encounter = roll_creature_encounter(creature, rng=generator, wild=wild)
    profile = parse_creature_combat_profile(creature)

    count = encounter["count"]
    monsters: list[dict[str, Any]] = [
        {
            "index": ind["index"],
            "label": f"{creature['name']} #{ind['index']}" if count > 1 else creature["name"],
            "max_hp": ind["hp"],
            "current_hp": ind["hp"],
            "alive": True,
            "ac": profile["armor_class"],
        }
        for ind in encounter["individuals"]
    ]

    player_dx = character.attributes.dexterity if character is not None else 10
    monster_dx = 10
    player_tiebreaker = roll_dice(1, 6, rng=generator)
    monster_tiebreaker = roll_dice(1, 6, rng=generator)

    if player_dx > monster_dx:
        first_actor = "player"
        init_note = f"Player DX {player_dx} > Monster DX {monster_dx}: Player acts first."
    elif monster_dx > player_dx:
        first_actor = "monster"
        init_note = f"Monster DX {monster_dx} > Player DX {player_dx}: Monsters act first."
    elif player_tiebreaker >= monster_tiebreaker:
        first_actor = "player"
        init_note = (
            f"DX tied at {player_dx} (1d6 tiebreaker: Player {player_tiebreaker} vs "
            f"Monster {monster_tiebreaker}): Player acts first."
        )
    else:
        first_actor = "monster"
        init_note = (
            f"DX tied at {player_dx} (1d6 tiebreaker: Player {player_tiebreaker} vs "
            f"Monster {monster_tiebreaker}): Monsters act first."
        )

    character_snapshot: dict[str, Any] | None = None
    if character is not None:
        character_snapshot = {
            "id": character.id,
            "name": character.name,
            "current_hp": character.current_hp,
            "max_hp": character.max_hp,
            "armor_class": character.armor_class,
            "dexterity": character.attributes.dexterity,
            "physical_strength": character.attributes.physical_strength,
            "constitution": character.attributes.constitution,
            "mental_strength": character.attributes.mental_strength,
            "equipped_weapons": [w.model_dump(mode="json") for w in character.equipped_weapons],
            "equipped_armor": (
                character.equipped_armor.model_dump(mode="json")
                if character.equipped_armor is not None
                else None
            ),
            "equipped_shield": character.equipped_shield,
        }

    log = [
        f"Encountered {count}x {creature['name']} (AC {profile['armor_class']}, "
        f"HD {profile['hit_dice']}, MS {profile['mental_strength']}, "
        f"Damage {profile['damage_dice']}).",
        init_note,
    ]

    return {
        "creature": creature,
        "profile": profile,
        "encounter": {
            "count": count,
            "wild": encounter["wild"],
            "has_wild_variant": encounter["has_wild_variant"],
            "number_appearing_expr": encounter["number_appearing_expr"],
            "hit_dice_expr": encounter["hit_dice_expr"],
            "total_hp": encounter["total_hp"],
        },
        "monsters": monsters,
        "total_initial_count": count,
        "melee_round": 1,
        "initiative": {
            "player_dx": player_dx,
            "monster_dx": monster_dx,
            "player_tiebreaker": player_tiebreaker,
            "monster_tiebreaker": monster_tiebreaker,
            "first_actor": first_actor,
            "note": init_note,
        },
        "character": character_snapshot,
        "log": log,
    }


def compute_weapon_fatigue_penalty(
    data: GameData,
    weapon: EquippedWeapon,
    melee_round: int,
    physical_strength: int,
) -> int:
    """Compute positive fatigue penalty magnitude for a weapon on a given melee round."""
    if weapon.is_powered or not weapon.fatigue_key or melee_round < 1:
        return 0
    matrices = data.matrices if isinstance(data.matrices, dict) else {}
    weapon_fatigue = matrices.get("fatigue_factors", {}).get("weapons", {})
    round_map = weapon_fatigue.get(weapon.fatigue_key)
    if not isinstance(round_map, dict) or not round_map:
        return 0

    parsed_rounds = {int(k): abs(int(v)) for k, v in round_map.items()}
    min_round = min(parsed_rounds)
    if melee_round < min_round:
        return 0

    max_round = max(parsed_rounds)
    if melee_round in parsed_rounds:
        raw_penalty = parsed_rounds[melee_round]
    else:
        raw_penalty = parsed_rounds[max_round] + (melee_round - max_round)

    ps_relief = max(0, physical_strength - 15)
    return max(0, raw_penalty - ps_relief)


def resolve_player_weapon_attack(
    data: GameData,
    character: CharacterSheet,
    weapon: EquippedWeapon,
    target_ac: int,
    target_hp: int,
    melee_round: int = 1,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Resolve a player weapon attack using Physical Attack Matrix I, fatigue, and ammo."""
    generator = rng if rng is not None else random.Random()
    safe_ac = _clamp(target_ac, 1, 10)
    safe_round = max(1, melee_round)

    if weapon.shots_remaining is not None and weapon.shots_remaining <= 0:
        return {
            "weapon_id": weapon.id,
            "weapon_name": weapon.name,
            "weapon_class": weapon.weapon_class,
            "effective_weapon_class": weapon.weapon_class,
            "fatigue_penalty": 0,
            "melee_round": safe_round,
            "can_attack": False,
            "out_of_ammo": True,
            "hit": False,
            "needed_roll": None,
            "raw_roll": None,
            "dx_modifier": character.modifiers.dx_to_hit_mod,
            "modified_roll": None,
            "damage_dice": weapon.damage_dice,
            "damage_rolls": [],
            "ps_damage_mod": 0,
            "damage": 0,
            "previous_target_hp": target_hp,
            "new_target_hp": target_hp,
            "target_defeated": target_hp <= 0,
            "shots_remaining": 0,
            "special_effect": None,
            "log_line": f"{character.name or 'Character'} cannot fire {weapon.name}: out of ammo/charges!",
        }

    fatigue_penalty = compute_weapon_fatigue_penalty(
        data,
        weapon=weapon,
        melee_round=safe_round,
        physical_strength=character.attributes.physical_strength,
    )

    m1 = resolve_physical_attack_m1(
        data,
        weapon_class=weapon.weapon_class,
        target_ac=safe_ac,
        dx_score=character.attributes.dexterity,
        fatigue_penalty=fatigue_penalty,
        rng=generator,
    )

    can_attack = bool(m1["can_attack"])
    shots_remaining = weapon.shots_remaining
    if can_attack and shots_remaining is not None:
        shots_remaining = max(0, shots_remaining - 1)

    hit = bool(m1["hit"])
    damage = 0
    damage_rolls: list[int] = []
    ps_damage_mod = 0 if weapon.is_ranged else character.modifiers.ps_damage_mod
    special_effect: str | None = None

    if hit:
        try:
            rolled = parse_and_roll(weapon.damage_dice, rng=generator)
            damage_rolls = list(rolled.rolls)
            damage = max(1, rolled.total + ps_damage_mod)
        except ValueError:
            damage = 0
            special_effect = weapon.damage_dice

    new_target_hp = max(0, target_hp - damage)
    target_defeated = new_target_hp <= 0

    attacker_name = character.name or "Character"
    if not can_attack:
        log_line = (
            f"{attacker_name} is too fatigued to strike with {weapon.name} "
            f"(Round {safe_round}, Fatigue -{fatigue_penalty})."
        )
    elif hit:
        if special_effect:
            log_line = (
                f"{attacker_name} HITS with {weapon.name} (WC {m1['effective_weapon_class']} vs AC {safe_ac}: "
                f"rolled {m1['raw_roll']}{m1['dx_modifier']:+d}={m1['modified_roll']} vs {m1['needed_roll']}+) "
                f"-> Special effect: {special_effect}."
            )
        else:
            ps_part = f" {ps_damage_mod:+d} PS" if ps_damage_mod else ""
            log_line = (
                f"{attacker_name} HITS with {weapon.name} (WC {m1['effective_weapon_class']} vs AC {safe_ac}: "
                f"rolled {m1['raw_roll']}{m1['dx_modifier']:+d}={m1['modified_roll']} vs {m1['needed_roll']}+) "
                f"for {damage} damage ({weapon.damage_dice}{ps_part}; HP {target_hp} -> {new_target_hp})."
            )
    else:
        log_line = (
            f"{attacker_name} MISSES with {weapon.name} (WC {m1['effective_weapon_class']} vs AC {safe_ac}: "
            f"rolled {m1['raw_roll']}{m1['dx_modifier']:+d}={m1['modified_roll']}, needed {m1['needed_roll']}+)."
        )

    return {
        "weapon_id": weapon.id,
        "weapon_name": weapon.name,
        "weapon_class": weapon.weapon_class,
        "effective_weapon_class": m1["effective_weapon_class"],
        "fatigue_penalty": fatigue_penalty,
        "melee_round": safe_round,
        "can_attack": can_attack,
        "out_of_ammo": False,
        "hit": hit,
        "needed_roll": m1["needed_roll"],
        "raw_roll": m1["raw_roll"],
        "dx_modifier": m1["dx_modifier"],
        "modified_roll": m1["modified_roll"],
        "damage_dice": weapon.damage_dice,
        "damage_rolls": damage_rolls,
        "ps_damage_mod": ps_damage_mod,
        "damage": damage,
        "previous_target_hp": target_hp,
        "new_target_hp": new_target_hp,
        "target_defeated": target_defeated,
        "shots_remaining": shots_remaining,
        "special_effect": special_effect,
        "log_line": log_line,
    }


def _is_damaging_mental_mutation(mutation_name: str) -> bool:
    lowered = mutation_name.strip().lower()
    return any(keyword in lowered for keyword in _DAMAGING_MENTAL_KEYWORDS)


def resolve_player_mental_attack(
    data: GameData,
    character: CharacterSheet,
    mutation_name: str,
    target_ms: int,
    target_hp: int,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Resolve a player psionic attack on the 1978 Mental Attack Matrix."""
    generator = rng if rng is not None else random.Random()
    attacker_ms = _clamp(character.attributes.mental_strength, 3, 18)
    defender_ms = _clamp(target_ms, 3, 18)

    result = resolve_mental_attack(
        data,
        attacker_ms=attacker_ms,
        defender_ms=defender_ms,
        rng=generator,
    )

    is_damaging = _is_damaging_mental_mutation(mutation_name)
    damage_rolls: list[int] = []
    damage = 0
    effect_note = ""

    if result["hit"]:
        if is_damaging:
            damage_rolls = roll_individual(2, 6, rng=generator)
            damage = sum(damage_rolls)
            effect_note = f"Inflicts {damage} psychic damage (2d6: {damage_rolls})."
        else:
            effect_note = f"{mutation_name} takes effect on target (non-damaging utility mutation)."
    elif result["no_effect"]:
        effect_note = "Target Mental Strength is too high; no effect (NE)."
    else:
        effect_note = "Target resists the mental assault."

    new_target_hp = max(0, target_hp - damage)
    target_defeated = new_target_hp <= 0
    attacker_name = character.name or "Character"

    if result["auto_hit"]:
        roll_desc = "Auto-Hit (A)"
    elif result["no_effect"]:
        roll_desc = "No Effect (NE)"
    else:
        roll_desc = f"rolled {result['raw_roll']} vs {result['needed_roll']}+"

    if result["hit"] and is_damaging:
        log_line = (
            f"{attacker_name} uses {mutation_name} (MS {attacker_ms} vs MS {defender_ms}: {roll_desc}) "
            f"-> HIT for {damage} psychic damage (HP {target_hp} -> {new_target_hp})."
        )
    elif result["hit"]:
        log_line = (
            f"{attacker_name} uses {mutation_name} (MS {attacker_ms} vs MS {defender_ms}: {roll_desc}) "
            f"-> {effect_note}"
        )
    else:
        log_line = (
            f"{attacker_name} uses {mutation_name} (MS {attacker_ms} vs MS {defender_ms}: {roll_desc}) "
            f"-> MISS. {effect_note}"
        )

    return {
        "mutation_name": mutation_name,
        "is_damaging": is_damaging,
        "attacker_ms": attacker_ms,
        "defender_ms": defender_ms,
        "needed_roll": result["needed_roll"],
        "raw_roll": result["raw_roll"],
        "auto_hit": result["auto_hit"],
        "no_effect": result["no_effect"],
        "hit": result["hit"],
        "damage_rolls": damage_rolls,
        "damage": damage,
        "previous_target_hp": target_hp,
        "new_target_hp": new_target_hp,
        "target_defeated": target_defeated,
        "effect_note": effect_note,
        "log_line": log_line,
    }


def resolve_monster_turn(
    data: GameData,
    creature: dict[str, Any],
    living_monsters: list[dict[str, Any]],
    total_initial_count: int,
    character_ac: int,
    character_cn: int,
    character_hp: int,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Resolve all living monsters' attacks (Matrix II), hazards, and 1978 Morale."""
    generator = rng if rng is not None else random.Random()
    profile = parse_creature_combat_profile(creature)
    safe_ac = _clamp(character_ac, 1, 10)
    safe_cn = _clamp(character_cn, 3, 18)

    active_monsters = [m for m in living_monsters if m.get("alive", True)]
    log_lines: list[str] = []

    morale: dict[str, Any] = {
        "checked": False,
        "rolls": [],
        "total": None,
        "threshold": 7,
        "outcome": "not_checked",
        "retreated": False,
        "note": "Morale check not triggered (more than half of group remains).",
    }

    if active_monsters and total_initial_count > 0 and len(active_monsters) <= total_initial_count / 2:
        morale_rolls = roll_individual(2, 6, rng=generator)
        morale_total = sum(morale_rolls)
        retreated = morale_total > 7
        morale = {
            "checked": True,
            "rolls": morale_rolls,
            "total": morale_total,
            "threshold": 7,
            "outcome": "retreats" if retreated else "holds",
            "retreated": retreated,
            "note": (
                f"Morale check (2d6 {morale_rolls} = {morale_total} > 7): "
                f"{creature['name']} force breaks and RETREATS!"
                if retreated
                else f"Morale check (2d6 {morale_rolls} = {morale_total} <= 7): "
                f"{creature['name']} force HOLDS its ground!"
            ),
        }
        log_lines.append(morale["note"])
        if retreated:
            return {
                "creature_slug": creature["slug"],
                "creature_name": creature["name"],
                "morale": morale,
                "attacks": [],
                "total_damage": 0,
                "previous_character_hp": character_hp,
                "new_character_hp": character_hp,
                "character_defeated": character_hp <= 0,
                "hazard_death": False,
                "log_lines": log_lines,
            }

    attacks: list[dict[str, Any]] = []
    total_damage = 0
    hazard_death = False

    for idx, monster in enumerate(active_monsters, start=1):
        label = str(monster.get("label") or f"{creature['name']} #{monster.get('index', idx)}")
        m2 = resolve_physical_attack_m2(
            data,
            attacker_hd=profile["hit_dice"],
            target_ac=safe_ac,
            rng=generator,
        )

        hit = bool(m2["hit"])
        damage = 0
        damage_rolls: list[int] = []
        poison_result: dict[str, Any] | None = None
        radiation_result: dict[str, Any] | None = None

        if hit:
            rolled = parse_and_roll(profile["damage_dice"], rng=generator)
            damage = max(1, rolled.total)
            damage_rolls = list(rolled.rolls)
            total_damage += damage
            line = (
                f"{label} HITS (HD {profile['hit_dice']} [{m2['hd_bracket']}] vs AC {safe_ac}: "
                f"rolled {m2['raw_roll']} vs {m2['needed_roll']}+) "
                f"for {damage} damage ({profile['damage_dice']})."
            )

            if profile["poison_intensity"] is not None or profile["poison_random"]:
                p_int = (
                    profile["poison_intensity"]
                    if profile["poison_intensity"] is not None
                    else roll_dice(3, 6, rng=generator)
                )
                poison_result = resolve_poison(
                    data,
                    intensity=p_int,
                    constitution=safe_cn,
                    rng=generator,
                )
                if poison_result.get("damage_total"):
                    total_damage += int(poison_result["damage_total"])
                if poison_result.get("is_death"):
                    hazard_death = True
                line += f" Poison (Int {p_int} vs CN {safe_cn}): {poison_result['label']}."

            if profile["radiation_intensity"] is not None or profile["radiation_random"]:
                r_int = (
                    profile["radiation_intensity"]
                    if profile["radiation_intensity"] is not None
                    else roll_dice(3, 6, rng=generator)
                )
                radiation_result = resolve_radiation(
                    data,
                    intensity=r_int,
                    constitution=safe_cn,
                    rng=generator,
                )
                if radiation_result.get("damage_total"):
                    total_damage += int(radiation_result["damage_total"])
                if radiation_result.get("is_death"):
                    hazard_death = True
                line += f" Radiation (Int {r_int} vs CN {safe_cn}): {radiation_result['label']}."
        else:
            line = (
                f"{label} MISSES (HD {profile['hit_dice']} [{m2['hd_bracket']}] vs AC {safe_ac}: "
                f"rolled {m2['raw_roll']}, needed {m2['needed_roll']}+)."
            )

        log_lines.append(line)
        attacks.append(
            {
                "monster_index": monster.get("index", idx),
                "monster_label": label,
                "attacker_hd": profile["hit_dice"],
                "hd_bracket": m2["hd_bracket"],
                "target_ac": safe_ac,
                "needed_roll": m2["needed_roll"],
                "raw_roll": m2["raw_roll"],
                "hit": hit,
                "damage_dice": profile["damage_dice"],
                "damage_rolls": damage_rolls,
                "damage": damage,
                "poison": poison_result,
                "radiation": radiation_result,
                "log_line": line,
            }
        )

    new_character_hp = character_hp - total_damage
    character_defeated = new_character_hp <= 0 or hazard_death

    return {
        "creature_slug": creature["slug"],
        "creature_name": creature["name"],
        "morale": morale,
        "attacks": attacks,
        "total_damage": total_damage,
        "previous_character_hp": character_hp,
        "new_character_hp": new_character_hp,
        "character_defeated": character_defeated,
        "hazard_death": hazard_death,
        "log_lines": log_lines,
    }


def resolve_combat_aftermath(
    data: GameData,
    defeated_max_hps: list[int],
    roll_salvage_loot: bool = True,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Award 1978 Gamma World XP (sum of defeated monster max HP) and optional salvage."""
    generator = rng if rng is not None else random.Random()
    cleaned_hps = [max(0, int(hp)) for hp in defeated_max_hps]
    xp_awarded = sum(cleaned_hps)
    salvage = roll_salvage(rng=generator, data=data) if roll_salvage_loot else None

    if salvage:
        salvage_summary = f" Salvage (d100={salvage['roll']}): {salvage['description']} ({salvage['condition']['condition']})."
    else:
        salvage_summary = ""

    return {
        "defeated_count": len(cleaned_hps),
        "defeated_max_hps": cleaned_hps,
        "xp_awarded": xp_awarded,
        "salvage": salvage,
        "log_line": f"Combat victory! Earned {xp_awarded} XP from {len(cleaned_hps)} defeated foe(s).{salvage_summary}",
    }
