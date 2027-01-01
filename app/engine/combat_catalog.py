"""Complete 1978 Gamma World 1st Edition combat rules registry.

Pure Python module (no FastAPI imports) mapping all 49 numbered physical
mutations, all 49 numbered mental mutations, all 80 artifacts from
``data/artifacts.json``, and common primitive combat gear to structured
combat mechanics.
"""

from __future__ import annotations

import copy
import re
from typing import Any

from app.engine.characters import CharacterSheet, MutationCategory, MutationEntry

_PAREN_STRIP_RE = re.compile(r"\([^)]*\)")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


def _normalize_key(text: str) -> str:
    return text.strip().lower()


def _normalize_slug(text: str) -> str:
    cleaned = _NON_ALNUM_RE.sub("-", text.strip().lower()).strip("-")
    return cleaned


def _phys_rule(
    name: str,
    kind: str,
    summary: str,
    *,
    damage_dice: str | None = None,
    attack_type: str = "special",
    flavor_kind: str = "generic",
    radiation_intensity: int | None = None,
    radiation_random: bool = False,
    stuns_target_turns: int = 0,
    tear_gas_turns: int = 0,
    uses_per_encounter: int | None = None,
    cooldown_turns: int = 0,
    hits_all_enemies: bool = False,
    ac_bonus: int = 0,
    natural_ac: int | None = None,
    to_hit_mod: int = 0,
    ranged_to_hit_mod: int = 0,
    melee_damage_bonus_dice: str | None = None,
    weapon_damage_bonus_dice: str | None = None,
    melee_damage_flat: int = 0,
    incoming_damage_mult: float = 1.0,
    regen_per_turn: int = 0,
    bleed_on_hit: bool = False,
    no_poison_resistance: bool = False,
    reflects_energy: bool = False,
    evasion_penalty_to_enemies: int = 0,
    initiative_bonus: int = 0,
    poison_intensity: int | None = None,
    barrier_hp: int = 0,
    heal_dice: str | None = None,
    badge_label: str | None = None,
    badge_tone: str | None = None,
) -> dict[str, Any]:
    combat_usable = kind in ("active_attack", "active_buff", "active_heal")
    return {
        "name": name,
        "kind": kind,
        "combat_usable": combat_usable,
        "summary": summary,
        "damage_dice": damage_dice,
        "attack_type": attack_type,
        "flavor_kind": flavor_kind,
        "radiation_intensity": radiation_intensity,
        "radiation_random": radiation_random,
        "poison_intensity": poison_intensity,
        "barrier_hp": barrier_hp,
        "heal_dice": heal_dice,
        "stuns_target_turns": stuns_target_turns,
        "tear_gas_turns": tear_gas_turns,
        "uses_per_encounter": uses_per_encounter,
        "cooldown_turns": cooldown_turns,
        "hits_all_enemies": hits_all_enemies,
        "ac_bonus": ac_bonus,
        "natural_ac": natural_ac,
        "to_hit_mod": to_hit_mod,
        "ranged_to_hit_mod": ranged_to_hit_mod,
        "melee_damage_bonus_dice": melee_damage_bonus_dice,
        "weapon_damage_bonus_dice": weapon_damage_bonus_dice,
        "melee_damage_flat": melee_damage_flat,
        "incoming_damage_mult": incoming_damage_mult,
        "regen_per_turn": regen_per_turn,
        "bleed_on_hit": bleed_on_hit,
        "no_poison_resistance": no_poison_resistance,
        "reflects_energy": reflects_energy,
        "evasion_penalty_to_enemies": evasion_penalty_to_enemies,
        "initiative_bonus": initiative_bonus,
        "badge_label": badge_label or name,
        "badge_tone": badge_tone or ("danger" if kind == "defect" else "gold"),
    }


def _ment_rule(
    name: str,
    kind: str,
    summary: str,
    *,
    damage_dice: str | None = None,
    escalating_max_dice: int | None = None,
    flat_damage: int | None = None,
    leeches_hp: bool = False,
    hits_all_enemies: bool = False,
    drains_to_one_hp: bool = False,
    incapacitates_caster_dice: str | None = None,
    barrier_dice: str | None = None,
    absorption_self_hp: bool = False,
    heals_full: bool = False,
    stuns_target_turns: int = 0,
    negates_lasers: bool = False,
    evasion_penalty_to_enemies: int = 0,
    doubles_ps_dx: bool = False,
    doubles_next_attack: bool = False,
    molecular_disruption: bool = False,
    cooldown_turns: int = 0,
    uses_per_encounter: int | None = None,
    ms_bonus: int = 0,
    ms_override: int | None = None,
    to_hit_mod: int = 0,
    damage_per_die_bonus: int = 0,
    weapon_damage_bonus_dice: str | None = None,
    incoming_damage_mult: float = 1.0,
    backfire_chance: float = 0.0,
    reflects_mental: bool = False,
    initiative_bonus: int = 0,
    extra_mental_save: bool = False,
    badge_label: str | None = None,
    badge_tone: str | None = None,
) -> dict[str, Any]:
    combat_usable = kind in ("active_attack", "active_defense", "active_heal", "active_buff")
    return {
        "name": name,
        "kind": kind,
        "combat_usable": combat_usable,
        "summary": summary,
        "damage_dice": damage_dice,
        "escalating_max_dice": escalating_max_dice,
        "flat_damage": flat_damage,
        "leeches_hp": leeches_hp,
        "hits_all_enemies": hits_all_enemies,
        "drains_to_one_hp": drains_to_one_hp,
        "incapacitates_caster_dice": incapacitates_caster_dice,
        "barrier_dice": barrier_dice,
        "absorption_self_hp": absorption_self_hp,
        "heals_full": heals_full,
        "stuns_target_turns": stuns_target_turns,
        "negates_lasers": negates_lasers,
        "evasion_penalty_to_enemies": evasion_penalty_to_enemies,
        "doubles_ps_dx": doubles_ps_dx,
        "doubles_next_attack": doubles_next_attack,
        "molecular_disruption": molecular_disruption,
        "cooldown_turns": cooldown_turns,
        "uses_per_encounter": uses_per_encounter,
        "ms_bonus": ms_bonus,
        "ms_override": ms_override,
        "to_hit_mod": to_hit_mod,
        "damage_per_die_bonus": damage_per_die_bonus,
        "weapon_damage_bonus_dice": weapon_damage_bonus_dice,
        "incoming_damage_mult": incoming_damage_mult,
        "backfire_chance": backfire_chance,
        "reflects_mental": reflects_mental,
        "initiative_bonus": initiative_bonus,
        "extra_mental_save": extra_mental_save,
        "badge_label": badge_label or name,
        "badge_tone": badge_tone or ("danger" if kind == "defect" else "gold"),
    }


def _artifact_rule(
    item_id: str,
    name: str,
    combat_role: str,
    summary: str,
    *,
    weapon_class: int | None = None,
    armor_class: int | None = None,
    damage_dice: str | None = None,
    aoe_max_targets: int = 1,
    stun_turns: int = 0,
    is_stunning_damage: bool = False,
    tear_gas_turns: int = 0,
    poison_intensity: int | None = None,
    poison_random: bool = False,
    radiation_intensity: int | None = None,
    radiation_beams: int = 1,
    mutation_bomb: bool = False,
    instant_kill: bool = False,
    negation_effect: bool = False,
    heal_dice: str | None = None,
    ps_bonus: int = 0,
    dx_bonus: int = 0,
    ms_bonus: int = 0,
    damage_reduction: int = 0,
    cures_conditions: list[str] | None = None,
    radiation_immune: bool = False,
    barrier_dice: str | None = None,
    energy_damage_reduction: float = 0.0,
    force_field_per_turn: int = 0,
    energy_absorption_per_turn: int | None = None,
    built_in_weapon: dict[str, Any] | None = None,
) -> dict[str, Any]:
    resolved_energy_absorption = (
        int(energy_absorption_per_turn)
        if energy_absorption_per_turn is not None
        else int(force_field_per_turn)
    )
    return {
        "id": item_id,
        "name": name,
        "combat_role": combat_role,
        "combat_usable": combat_role != "non_combat",
        "summary": summary,
        "weapon_class": weapon_class,
        "armor_class": armor_class,
        "damage_dice": damage_dice,
        "aoe_max_targets": aoe_max_targets,
        "stun_turns": stun_turns,
        "is_stunning_damage": is_stunning_damage,
        "tear_gas_turns": tear_gas_turns,
        "poison_intensity": poison_intensity,
        "poison_random": poison_random,
        "radiation_intensity": radiation_intensity,
        "radiation_beams": radiation_beams,
        "mutation_bomb": mutation_bomb,
        "instant_kill": instant_kill,
        "negation_effect": negation_effect,
        "heal_dice": heal_dice,
        "ps_bonus": ps_bonus,
        "dx_bonus": dx_bonus,
        "ms_bonus": ms_bonus,
        "damage_reduction": damage_reduction,
        "cures_conditions": list(cures_conditions) if cures_conditions else [],
        "radiation_immune": radiation_immune,
        "barrier_dice": barrier_dice,
        "energy_damage_reduction": energy_damage_reduction,
        "force_field_per_turn": force_field_per_turn,
        "energy_absorption_per_turn": resolved_energy_absorption,
        "built_in_weapon": dict(built_in_weapon) if built_in_weapon else None,
    }


# ---------------------------------------------------------------------------
# 1. All 49 Numbered Physical Mutations (1978 Gamma World 1E)
# ---------------------------------------------------------------------------

PHYSICAL_MUTATION_COMBAT_RULES: dict[str, dict[str, Any]] = {
    "attraction odor": _phys_rule(
        "Attraction Odor",
        "defect",
        "Secretes a scent that draws nearby carnivores into combat.",
        badge_label="Attraction Odor (Draws Predators)",
        badge_tone="danger",
    ),
    "body structure change": _phys_rule(
        "Body Structure Change",
        "defect",
        "Altered internal biology weakens structural durability against impact.",
        badge_label="Body Structure Change",
        badge_tone="danger",
    ),
    "chameleon powers": _phys_rule(
        "Chameleon Powers",
        "active_buff",
        "Blends instantaneously with surroundings, imposing -2 penalty on enemy attacks.",
        attack_type="special",
        flavor_kind="chameleon",
        evasion_penalty_to_enemies=2,
        uses_per_encounter=None,
    ),
    "density control": _phys_rule(
        "Density Control",
        "active_buff",
        "Compresses molecular structure to gain -2 Armor Class bonus in combat.",
        attack_type="special",
        flavor_kind="density",
        ac_bonus=-2,
        uses_per_encounter=None,
    ),
    "diminished sense": _phys_rule(
        "Diminished Sense",
        "defect",
        "Impaired sensory organ increases risk of ambush and environmental hazards.",
        badge_label="Diminished Sense",
        badge_tone="danger",
    ),
    "double physical pain": _phys_rule(
        "Double Physical Pain",
        "defect",
        "Extreme pain hypersensitivity doubles all physical damage sustained.",
        incoming_damage_mult=2.0,
        badge_label="Double Physical Pain (2x Dmg)",
        badge_tone="danger",
    ),
    "electrical generation": _phys_rule(
        "Electrical Generation",
        "active_attack",
        "Emits an eel-like 3d6 electrical shock each melee turn on touch.",
        damage_dice="3d6",
        attack_type="melee",
        flavor_kind="electrical",
        uses_per_encounter=None,
    ),
    "fat cell accumulation": _phys_rule(
        "Fat Cell Accumulation",
        "defect",
        "Doubled body mass hampers agility (-1 to-hit, +1 AC penalty).",
        to_hit_mod=-1,
        ac_bonus=1,
        badge_label="Fat Cell Accumulation (-1 Hit, +1 AC)",
        badge_tone="danger",
    ),
    "gas generation - musk": _phys_rule(
        "Gas Generation - Musk",
        "active_attack",
        "Expels a choking 10m musk cloud, stunning the target 1 turn and fouling enemy aim.",
        attack_type="ranged",
        flavor_kind="gas",
        stuns_target_turns=1,
        tear_gas_turns=2,
        uses_per_encounter=None,
    ),
    "heat generation": _phys_rule(
        "Heat Generation",
        "active_attack",
        "Casts searing 4d6 heat beams from hands up to 15m every 3 melee turns.",
        damage_dice="4d6",
        attack_type="ranged",
        flavor_kind="heat",
        cooldown_turns=3,
        uses_per_encounter=None,
    ),
    "heightened balance": _phys_rule(
        "Heightened Balance",
        "non_combat",
        "Maintains perfect balance on ledges, ropes, and walls; non-combat utility.",
    ),
    "heightened constitution": _phys_rule(
        "Heightened Constitution",
        "passive",
        "Grants +2 HP per CN, poison resistance 18, and +3 radiation resistance.",
        badge_label="Heightened CN (Poison 18, +3 Rad)",
        badge_tone="ok",
    ),
    "heightened dexterity": _phys_rule(
        "Heightened Dexterity",
        "passive",
        "Superhuman agility improves Armor Class (-1 AC bonus; AC 4 unarmored).",
        ac_bonus=-1,
        natural_ac=4,
        badge_label="Heightened DX (-1 AC / Base AC 4)",
        badge_tone="ok",
    ),
    "heightened hearing": _phys_rule(
        "Heightened Hearing",
        "passive",
        "Detects faintest sounds within 60m; cannot be surprised (+1 initiative).",
        initiative_bonus=1,
        badge_label="Heightened Hearing (No Surprise, +1 Init)",
        badge_tone="ok",
    ),
    "heightened precision": _phys_rule(
        "Heightened Precision",
        "passive",
        "Identifies weak points for +2 to-hit and +2d6 bonus weapon damage.",
        to_hit_mod=2,
        weapon_damage_bonus_dice="2d6",
        badge_label="Heightened Precision (+2 Hit, +2d6 Dmg)",
        badge_tone="gold",
    ),
    "heightened smell": _phys_rule(
        "Heightened Smell",
        "passive",
        "Tracks scents up to 60m and prevents upwind ambushes by non-plant foes.",
        badge_label="Heightened Smell (No Upwind Ambush)",
        badge_tone="ok",
    ),
    "heightened strength": _phys_rule(
        "Heightened Strength",
        "passive",
        "Inflicts +3d6 bonus melee damage with non-powered weapons.",
        melee_damage_bonus_dice="3d6",
        badge_label="Heightened Strength (+3d6 Melee)",
        badge_tone="gold",
    ),
    "heightened taste": _phys_rule(
        "Heightened Taste",
        "non_combat",
        "Detects poisons and tests edibility by touch of the tongue; non-combat.",
    ),
    "heightened touch": _phys_rule(
        "Heightened Touch",
        "non_combat",
        "Senses structural weaknesses in locks and aids artifact operation; non-combat.",
    ),
    "heightened vision": _phys_rule(
        "Heightened Vision",
        "passive",
        "Sees clearly up to 3 km across IR and UV spectra (+1 ranged to-hit).",
        ranged_to_hit_mod=1,
        badge_label="Heightened Vision (+1 Ranged Hit)",
        badge_tone="gold",
    ),
    "hemophilia": _phys_rule(
        "Hemophilia",
        "defect",
        "Clotting deficiency causes continuous bleeding after taking any hit.",
        bleed_on_hit=True,
        badge_label="Hemophilia (Bleeds on Hit)",
        badge_tone="danger",
    ),
    "increased metabolism": _phys_rule(
        "Increased Metabolism",
        "defect",
        "High caloric burn requires feeding every 5th melee round or losing PS and HP.",
        badge_label="Increased Metabolism (5-Turn Hunger)",
        badge_tone="danger",
    ),
    "increased speed": _phys_rule(
        "Increased Speed",
        "passive",
        "Moves at double speed (+4 initiative) and strikes twice per melee turn.",
        initiative_bonus=4,
        badge_label="Increased Speed (+4 Init, 2x Strike)",
        badge_tone="gold",
    ),
    "infravision": _phys_rule(
        "Infravision",
        "passive",
        "Sees heat signatures in darkness; bright laser or fire flashes may blind.",
        badge_label="Infravision (Thermal Sight)",
        badge_tone="ok",
    ),
    "light generation": _phys_rule(
        "Light Generation",
        "active_attack",
        "Flashes intense eye beams (10m) blinding targets (-4 AC/to-hit, stunned 2 turns).",
        attack_type="ranged",
        flavor_kind="light",
        stuns_target_turns=2,
        uses_per_encounter=None,
    ),
    "multiple body parts": _phys_rule(
        "Multiple Body Parts",
        "passive",
        "Extra limbs or eyes provide additional tactical reach and utility.",
        badge_label="Multiple Body Parts",
        badge_tone="gold",
    ),
    "new body parts": _phys_rule(
        "New Body Parts",
        "passive",
        "Evolved organs such as pincers, antennae, or radiation feelers aid survival.",
        badge_label="New Body Parts",
        badge_tone="ok",
    ),
    "no resistance to bacteria": _phys_rule(
        "No Resistance to Bacteria",
        "defect",
        "Cuts and monster scratches risk severe post-combat bacterial infection.",
        badge_label="No Bacteria Resistance",
        badge_tone="danger",
    ),
    "no resistance to poison": _phys_rule(
        "No Resistance to Poison",
        "defect",
        "Zero natural poison resistance; any venom exposure is lethal without antidote.",
        no_poison_resistance=True,
        badge_label="No Poison Resistance (Lethal)",
        badge_tone="danger",
    ),
    "no sensory nerve endings": _phys_rule(
        "No Sensory Nerve Endings",
        "defect",
        "Cannot feel pain or rear attacks; suffers +2 penalty on artifact diagram rolls.",
        badge_label="No Sensory Nerves",
        badge_tone="danger",
    ),
    "oversized body parts": _phys_rule(
        "Oversized Body Parts",
        "passive",
        "One enlarged anatomical feature grants heightened physical capability.",
        badge_label="Oversized Body Parts",
        badge_tone="ok",
    ),
    "partial carapace": _phys_rule(
        "Partial Carapace",
        "passive",
        "Thick shell over back and head provides natural AC 6 and halves covered-area hits.",
        natural_ac=6,
        badge_label="Partial Carapace (Base AC 6)",
        badge_tone="barrier",
    ),
    "photosynthetic skin": _phys_rule(
        "Photosynthetic Skin",
        "passive",
        "Heals 4x faster basking in sunlight; suffers +1 damage per die from heat and cold.",
        badge_label="Photosynthetic Skin (Sun Heal / Heat-Cold Weak)",
        badge_tone="ok",
    ),
    "physical reflection": _phys_rule(
        "Physical Reflection",
        "passive",
        "Reflective skin bounces intense energy attacks (lasers, heat, radiation) away.",
        reflects_energy=True,
        badge_label="Physical Reflection (Reflects Energy)",
        badge_tone="barrier",
    ),
    "poor respiratory system": _phys_rule(
        "Poor Respiratory System",
        "defect",
        "Must rest after 5 rounds of combat or faint for 1-6 minutes.",
        badge_label="Poor Respiratory System (5-Turn Limit)",
        badge_tone="danger",
    ),
    "quills/spines": _phys_rule(
        "Quills/Spines",
        "active_attack",
        "Hurls sharp quills/spines up to 3m for 1d6 damage (up to 3 volleys/encounter).",
        damage_dice="1d6",
        attack_type="ranged",
        flavor_kind="quills",
        uses_per_encounter=3,
    ),
    "radiated eyes": _phys_rule(
        "Radiated Eyes",
        "active_attack",
        "Emits a 3d6-intensity radiation blast from the eyes (10m range, every 4 turns).",
        attack_type="ranged",
        flavor_kind="radiation",
        radiation_intensity=12,
        radiation_random=True,
        cooldown_turns=4,
        uses_per_encounter=None,
    ),
    "regeneration": _phys_rule(
        "Regeneration",
        "passive",
        "Rapid cellular repair restores 1 HP per melee turn during combat.",
        regen_per_turn=1,
        badge_label="Regeneration (+1 HP/Turn)",
        badge_tone="ok",
    ),
    "shapechange": _phys_rule(
        "Shapechange",
        "non_combat",
        "Assumes outward form of a mammal, insect, or reptile over 2 inactive turns.",
    ),
    "shorter": _phys_rule(
        "Shorter",
        "passive",
        "Compact stature makes the mutant harder to hit (-1 AC) with -1 melee damage.",
        ac_bonus=-1,
        melee_damage_flat=-1,
        badge_label="Shorter (-1 AC, -1 Melee)",
        badge_tone="ok",
    ),
    "skin structure change": _phys_rule(
        "Skin Structure Change",
        "defect",
        "Fragile or light-sensitive skin increases vulnerability to damage and hazards.",
        badge_label="Skin Structure Change",
        badge_tone="danger",
    ),
    "sonic attack ability": _phys_rule(
        "Sonic Attack Ability",
        "active_attack",
        "Emits a 10m-radius 3d6 sonic shockwave hitting all foes (every 4 turns).",
        damage_dice="3d6",
        attack_type="area",
        flavor_kind="sonic",
        hits_all_enemies=True,
        cooldown_turns=4,
        uses_per_encounter=None,
    ),
    "symbiotic attachment": _phys_rule(
        "Symbiotic Attachment",
        "active_attack",
        "Latches onto target's nervous system in melee, dealing 1d4 and staggering 1 turn.",
        damage_dice="1d4",
        attack_type="melee",
        flavor_kind="generic",
        stuns_target_turns=1,
        uses_per_encounter=None,
    ),
    "taller": _phys_rule(
        "Taller",
        "passive",
        "Towering stature adds +2 non-powered melee damage with -1 to-hit penalty.",
        to_hit_mod=-1,
        melee_damage_flat=2,
        badge_label="Taller (+2 Melee, -1 Hit)",
        badge_tone="gold",
    ),
    "total carapace": _phys_rule(
        "Total Carapace",
        "passive",
        "Full-body armored shell grants natural AC 4 and halves all physical damage.",
        natural_ac=4,
        incoming_damage_mult=0.5,
        badge_label="Total Carapace (AC 4, 1/2 Dmg)",
        badge_tone="barrier",
    ),
    "ultravision": _phys_rule(
        "Ultravision",
        "non_combat",
        "Perceives UV emissions, radiation, energy cells, and active mental fields.",
    ),
    "vision defect": _phys_rule(
        "Vision Defect",
        "defect",
        "Impaired vision penalizes combat accuracy (-2 melee, -4 ranged total).",
        to_hit_mod=-2,
        ranged_to_hit_mod=-2,
        badge_label="Vision Defect (-2 Hit, -2 Ranged)",
        badge_tone="danger",
    ),
    "weight decrease": _phys_rule(
        "Weight Decrease",
        "defect",
        "Reduced mass lowers physical strength and slows actions (-1 melee, -1 init).",
        melee_damage_flat=-1,
        initiative_bonus=-1,
        badge_label="Weight Decrease (-1 Melee, -1 Init)",
        badge_tone="danger",
    ),
    "wings": _phys_rule(
        "Wings",
        "passive",
        "Functional wings enable 12m/turn flight or aerial leaps (+1 initiative).",
        initiative_bonus=1,
        badge_label="Wings (Flight, +1 Init)",
        badge_tone="ok",
    ),
}


# ---------------------------------------------------------------------------
# 2. All 49 Numbered Mental Mutations (1978 Gamma World 1E)
# ---------------------------------------------------------------------------

MENTAL_MUTATION_COMBAT_RULES: dict[str, dict[str, Any]] = {
    "absorption": _ment_rule(
        "Absorption",
        "active_defense",
        "Raises a protective absorption buffer equal to current HP (1/encounter).",
        absorption_self_hp=True,
        uses_per_encounter=1,
    ),
    "anti-reflection": _ment_rule(
        "Anti-reflection",
        "defect",
        "25% chance each mental power use reverses back onto the caster.",
        backfire_chance=0.25,
        badge_label="Anti-reflection (25% Backfire)",
        badge_tone="danger",
    ),
    "complete mental block": _ment_rule(
        "Complete Mental Block",
        "defect",
        "Blind to and unable to perceive or interact with one specific creature/tech type.",
        badge_label="Complete Mental Block",
        badge_tone="danger",
    ),
    "cryokinesis": _ment_rule(
        "Cryokinesis",
        "active_attack",
        "Freezing mental assault at 25m; escalates from 1d6 up to 10d6 on consecutive turns.",
        damage_dice="1d6",
        escalating_max_dice=10,
        uses_per_encounter=None,
    ),
    "death field generation": _ment_rule(
        "Death Field Generation",
        "active_attack",
        "Drains all foes within 20m to 1 HP; incapacitates caster for 1d20 turns.",
        hits_all_enemies=True,
        drains_to_one_hp=True,
        incapacitates_caster_dice="1d20",
        uses_per_encounter=1,
    ),
    "de-evolution": _ment_rule(
        "De-evolution",
        "active_attack",
        "Regresses a mutant foe (30m), stripping abilities and staggering them 1 turn.",
        stuns_target_turns=1,
        uses_per_encounter=1,
    ),
    "density control (others)": _ment_rule(
        "Density Control (others)",
        "active_attack",
        "Alters an enemy's molecular density at 30m, immobilizing them for 2 turns.",
        stuns_target_turns=2,
        uses_per_encounter=None,
    ),
    "directional sense": _ment_rule(
        "Directional Sense",
        "non_combat",
        "Unerring spatial orientation; always able to retrace any route.",
    ),
    "dual brain": _ment_rule(
        "Dual Brain",
        "passive",
        "Grants two mental saving throws against psychic attacks and -1 on artifact rolls.",
        extra_mental_save=True,
        badge_label="Dual Brain (2 Mental Saves)",
        badge_tone="barrier",
    ),
    "empathy": _ment_rule(
        "Empathy",
        "non_combat",
        "Senses emotions and influences feelings of non-intelligent creatures up to 30m.",
    ),
    "epilepsy": _ment_rule(
        "Epilepsy",
        "defect",
        "Stress or combat risk triggering sudden immobilizing seizures.",
        badge_label="Epilepsy (Seizure Risk)",
        badge_tone="danger",
    ),
    "fear impulse": _ment_rule(
        "Fear Impulse",
        "defect",
        "Uncontrollable terror forces flight upon sighting a specific trigger.",
        badge_label="Fear Impulse",
        badge_tone="danger",
    ),
    "force field generation": _ment_rule(
        "Force Field Generation",
        "active_defense",
        "Projects an invisible 5d6 HP force barrier around the mutant (1/24 hours).",
        barrier_dice="5d6",
        uses_per_encounter=1,
    ),
    "genius capability": _ment_rule(
        "Genius Capability",
        "passive",
        "Exceptional military, scientific, or economic intellect (+1 tactical to-hit).",
        to_hit_mod=1,
        badge_label="Genius Capability (+1 Hit)",
        badge_tone="gold",
    ),
    "heightened brain talent": _ment_rule(
        "Heightened Brain Talent",
        "passive",
        "Grants 2 mental saving throws, lie detection, and 3x faster artifact study.",
        extra_mental_save=True,
        badge_label="Heightened Brain Talent (2 Mental Saves)",
        badge_tone="barrier",
    ),
    "heightened intelligence": _ment_rule(
        "Heightened Intelligence",
        "passive",
        "Adds +4 to mental resistance (max 18) and -2 on artifact comprehension rolls.",
        ms_bonus=4,
        badge_label="Heightened Intelligence (+4 MS)",
        badge_tone="barrier",
    ),
    "hostility field": _ment_rule(
        "Hostility Field",
        "defect",
        "Unconscious 30m field provokes nearby beings (IN <= 16) to attack (20% chance).",
        badge_label="Hostility Field (Provokes Foes)",
        badge_tone="danger",
    ),
    "illusion generation": _ment_rule(
        "Illusion Generation",
        "active_attack",
        "Projects vivid hallucinations (30m), stunning target 2 turns and imposing -2 enemy aim.",
        stuns_target_turns=2,
        evasion_penalty_to_enemies=2,
        uses_per_encounter=None,
    ),
    "intuition": _ment_rule(
        "Intuition",
        "passive",
        "Anticipates enemy moves for +1 to-hit and +3 damage per die with any weapon.",
        to_hit_mod=1,
        damage_per_die_bonus=3,
        badge_label="Intuition (+1 Hit, +3/Die)",
        badge_tone="gold",
    ),
    "life leech": _ment_rule(
        "Life Leech",
        "active_attack",
        "Drains 6 HP/turn from all intelligent foes in range and adds temporary HP buffer.",
        flat_damage=6,
        leeches_hp=True,
        hits_all_enemies=True,
        uses_per_encounter=None,
    ),
    "light wave manipulation": _ment_rule(
        "Light Wave Manipulation",
        "active_defense",
        "Turns invisible (-2 enemy aim), creates darkness, and negates incoming laser blasts.",
        negates_lasers=True,
        evasion_penalty_to_enemies=2,
        uses_per_encounter=None,
    ),
    "magnetic control": _ment_rule(
        "Magnetic Control",
        "active_attack",
        "Hurls or twists ferrous metal objects within 100m for 2d6 damage (1/24 hours).",
        damage_dice="2d6",
        uses_per_encounter=1,
    ),
    "mass mind": _ment_rule(
        "Mass Mind",
        "non_combat",
        "Links mentally with allied mutants of like power to amplify range and strength.",
    ),
    "mental blast": _ment_rule(
        "Mental Blast",
        "active_attack",
        "Launches a 3d6 psychic blast within 15m (usable every other melee turn).",
        damage_dice="3d6",
        cooldown_turns=1,
        uses_per_encounter=None,
    ),
    "mental control": _ment_rule(
        "Mental Control",
        "active_attack",
        "Seizes control of a foe's mind within 15m, neutralizing them for 2 turns.",
        stuns_target_turns=2,
        uses_per_encounter=None,
    ),
    "mental control over physical state": _ment_rule(
        "Mental Control over Physical State",
        "active_buff",
        "Overrides pain and fatigue, doubling PS and DX in dire combat (1/encounter).",
        doubles_ps_dx=True,
        uses_per_encounter=1,
    ),
    "mental defenselessness": _ment_rule(
        "Mental Defenselessness",
        "defect",
        "Overrides Mental Strength to 3 against all psychic attacks.",
        ms_override=3,
        badge_label="Mental Defenselessness (MS 3)",
        badge_tone="danger",
    ),
    "mental defense shield": _ment_rule(
        "Mental Defense Shield",
        "passive",
        "Adds +4 to mental resistance (max 18) and detects mental mutants within 30m.",
        ms_bonus=4,
        badge_label="Mental Defense Shield (+4 MS)",
        badge_tone="barrier",
    ),
    "molecular disruption": _ment_rule(
        "Molecular Disruption",
        "active_attack",
        "5% x MS chance to disintegrate target at 30m; drops caster to 1 HP.",
        molecular_disruption=True,
        uses_per_encounter=1,
    ),
    "molecular understanding": _ment_rule(
        "Molecular Understanding",
        "passive",
        "Exploits material weaknesses for +1d6 weapon damage and instant Chart A artifact use.",
        weapon_damage_bonus_dice="1d6",
        badge_label="Molecular Understanding (+1d6 Dmg)",
        badge_tone="gold",
    ),
    "multiple damage": _ment_rule(
        "Multiple Damage",
        "defect",
        "Psychosomatic trauma doubles all damage sustained by the mutant.",
        incoming_damage_mult=2.0,
        badge_label="Multiple Damage (2x Dmg)",
        badge_tone="danger",
    ),
    "planar travel": _ment_rule(
        "Planar Travel",
        "non_combat",
        "Opens a 3x3m portal to an alternate plane of existence (1/week).",
    ),
    "poor dual brain": _ment_rule(
        "Poor Dual Brain",
        "defect",
        "Defective second brain interferes with primary cognition and mental powers.",
        badge_label="Poor Dual Brain",
        badge_tone="danger",
    ),
    "precognition": _ment_rule(
        "Precognition",
        "passive",
        "Senses imminent personal danger 3 minutes ahead (+2 initiative).",
        initiative_bonus=2,
        badge_label="Precognition (+2 Init)",
        badge_tone="gold",
    ),
    "pyrokinesis": _ment_rule(
        "Pyrokinesis",
        "active_attack",
        "Searing thermal assault at 25m; escalates from 1d6 up to 10d6 on consecutive turns.",
        damage_dice="1d6",
        escalating_max_dice=10,
        uses_per_encounter=None,
    ),
    "radar/sonar": _ment_rule(
        "Radar/Sonar",
        "passive",
        "Echolocates targets up to 30m in any light, granting +2 to-hit with all attacks.",
        to_hit_mod=2,
        badge_label="Radar/Sonar (+2 Hit)",
        badge_tone="gold",
    ),
    "reflection": _ment_rule(
        "Reflection",
        "passive",
        "Reflects incoming damage and mental assaults back onto attackers.",
        reflects_mental=True,
        badge_label="Reflection (Reflects Attacks)",
        badge_tone="barrier",
    ),
    "repulsion field": _ment_rule(
        "Repulsion Field",
        "active_defense",
        "Projects a 5d6 HP force barrier up to 15m, staggering foes 2 turns and imposing -2 aim.",
        barrier_dice="5d6",
        stuns_target_turns=2,
        evasion_penalty_to_enemies=2,
        uses_per_encounter=1,
    ),
    "sound imitation": _ment_rule(
        "Sound Imitation",
        "passive",
        "Echoes heard sounds and rebounds sonic attacks immediately after surviving them.",
        badge_label="Sound Imitation (Echoes Sonic)",
        badge_tone="barrier",
    ),
    "telekinesis": _ment_rule(
        "Telekinesis",
        "active_attack",
        "Hurls debris or slams foes within 15m for 2d6 telekinetic impact damage.",
        damage_dice="2d6",
        uses_per_encounter=None,
    ),
    "telekinetic arm": _ment_rule(
        "Telekinetic Arm",
        "active_attack",
        "Projects a 20m-long PS 18 psychic arm to strike targets for 2d6 damage.",
        damage_dice="2d6",
        uses_per_encounter=None,
    ),
    "telekinetic flight": _ment_rule(
        "Telekinetic Flight",
        "passive",
        "Mentally propels the mutant through the air at 1-20m/sec (+1 initiative).",
        initiative_bonus=1,
        badge_label="Telekinetic Flight (+1 Init)",
        badge_tone="ok",
    ),
    "telepathy": _ment_rule(
        "Telepathy",
        "non_combat",
        "Reads thoughts and communicates mentally across any language up to 10m.",
    ),
    "teleportation": _ment_rule(
        "Teleportation",
        "active_defense",
        "Blinks tactically out of harm's way, imposing -2 penalty to enemy attacks.",
        evasion_penalty_to_enemies=2,
        uses_per_encounter=None,
    ),
    "thought imitation": _ment_rule(
        "Thought Imitation",
        "passive",
        "Immediately returns any mental attack directed at the mutant.",
        reflects_mental=True,
        badge_label="Thought Imitation (Reflects Mental)",
        badge_tone="barrier",
    ),
    "time field manipulation": _ment_rule(
        "Time Field Manipulation",
        "non_combat",
        "Sends objects or self through time (requires IN 18 + Heightened Intelligence; drains half HP).",
    ),
    "total healing": _ment_rule(
        "Total Healing",
        "active_heal",
        "Restores all lost hit points instantly (1/24 hours, up to 4/week).",
        heals_full=True,
        uses_per_encounter=1,
    ),
    "weather manipulation": _ment_rule(
        "Weather Manipulation",
        "non_combat",
        "Gradually shifts regional weather over 6+ turns of unbroken concentration.",
    ),
    "will force": _ment_rule(
        "Will Force",
        "active_buff",
        "Channels sheer willpower to double the next attack's impact (1/24 hours).",
        doubles_next_attack=True,
        uses_per_encounter=1,
    ),
}


# ---------------------------------------------------------------------------
# 3. All 80 Artifacts from data/artifacts.json (1978 Gamma World 1E)
# ---------------------------------------------------------------------------

ARTIFACT_COMBAT_RULES: dict[str, dict[str, Any]] = {
    # --- Pistols (6) ---
    "slug-thrower": _artifact_rule(
        "slug-thrower",
        "Slug Thrower",
        "weapon",
        "WC 10 riot pistol firing stunning rubber slugs (1d6 stunning damage; KOs at half HP).",
        weapon_class=10,
        damage_dice="1d6",
        is_stunning_damage=True,
    ),
    "needler": _artifact_rule(
        "needler",
        "Needler",
        "weapon",
        "WC 11 silent dart pistol delivering intensity 17 poison or 2-turn paralysis darts.",
        weapon_class=11,
        stun_turns=2,
        poison_intensity=17,
    ),
    "stun-ray": _artifact_rule(
        "stun-ray",
        "Stun Ray",
        "weapon",
        "WC 12 solar-powered ray pistol stunning target for 3 combat turns on hit.",
        weapon_class=12,
        stun_turns=3,
    ),
    "laser-pistol": _artifact_rule(
        "laser-pistol",
        "Laser Pistol",
        "weapon",
        "WC 13 high-intensity laser beam dealing 5d6 damage (AC 1-2 deflects initial hits).",
        weapon_class=13,
        damage_dice="5d6",
    ),
    "mark-v-blaster": _artifact_rule(
        "mark-v-blaster",
        "Mark V Blaster",
        "weapon",
        "WC 14 disrupting ray pistol dealing 7d6 damage and boring a 10cm hole.",
        weapon_class=14,
        damage_dice="7d6",
    ),
    "black-ray-gun": _artifact_rule(
        "black-ray-gun",
        "Black Ray Gun",
        "weapon",
        "WC 15 lethal death-ray pistol instantly slaying unshielded living targets.",
        weapon_class=15,
        instant_kill=True,
    ),
    # --- Rifles (4) ---
    "stun-rifle": _artifact_rule(
        "stun-rifle",
        "Stun Rifle",
        "weapon",
        "WC 12 long-range stun rifle incapacitating targets for 3 combat turns.",
        weapon_class=12,
        stun_turns=3,
    ),
    "laser-rifle": _artifact_rule(
        "laser-rifle",
        "Laser Rifle",
        "weapon",
        "WC 13 precision laser rifle dealing 6d6 damage up to 300m.",
        weapon_class=13,
        damage_dice="6d6",
    ),
    "mark-vii-blaster-rifle": _artifact_rule(
        "mark-vii-blaster-rifle",
        "Mark VII Blaster Rifle",
        "weapon",
        "WC 14 heavy disruptor rifle dealing 8d6 damage up to 225m.",
        weapon_class=14,
        damage_dice="8d6",
    ),
    "fusion-rifle": _artifact_rule(
        "fusion-rifle",
        "Fusion Rifle",
        "weapon",
        "WC 16 atomic rifle firing 2 beams of intensity 18 radiation on the Radiation Matrix.",
        weapon_class=16,
        radiation_intensity=18,
        radiation_beams=2,
    ),
    # --- Energy Melee Weapons (4) ---
    "vibro-dagger": _artifact_rule(
        "vibro-dagger",
        "Vibro Dagger",
        "weapon",
        "WC 4 force-edge dagger dealing a flat 10 HP per hit (blocked by force fields).",
        weapon_class=4,
        damage_dice="10 HP",
    ),
    "vibro-blade": _artifact_rule(
        "vibro-blade",
        "Vibro Blade",
        "weapon",
        "WC 5 force-field sword dealing a flat 25 HP per hit (blocked by force fields).",
        weapon_class=5,
        damage_dice="25 HP",
    ),
    "energy-mace": _artifact_rule(
        "energy-mace",
        "Energy Mace",
        "weapon",
        "WC 5 energized war club dealing 30 HP per hit (blocked by energy shields).",
        weapon_class=5,
        damage_dice="30 HP",
    ),
    "stun-whip": _artifact_rule(
        "stun-whip",
        "Stun Whip",
        "weapon",
        "WC 6 3m energized whip stunning struck targets for 3 combat turns.",
        weapon_class=6,
        stun_turns=3,
    ),
    # --- Grenades (8) ---
    "tear-gas-grenade": _artifact_rule(
        "tear-gas-grenade",
        "Tear Gas Grenade",
        "throwable_aoe",
        "WC 8 thrown 10m tear gas cloud fouling up to 3 enemies' aim and AC for 3 turns.",
        weapon_class=8,
        aoe_max_targets=3,
        tear_gas_turns=3,
    ),
    "stun-grenade": _artifact_rule(
        "stun-grenade",
        "Stun Grenade",
        "throwable_aoe",
        "WC 8 thrown stun gas grenade incapacitating up to 3 foes for 3 turns.",
        weapon_class=8,
        aoe_max_targets=3,
        stun_turns=3,
    ),
    "poisonous-gas-grenade": _artifact_rule(
        "poisonous-gas-grenade",
        "Poisonous Gas Grenade",
        "throwable_aoe",
        "WC 8 thrown toxic cloud hitting up to 3 foes with random 3d6-intensity poison.",
        weapon_class=8,
        aoe_max_targets=3,
        poison_intensity=None,
        poison_random=True,
    ),
    "chemical-explosive-grenade": _artifact_rule(
        "chemical-explosive-grenade",
        "Chemical Explosive Grenade",
        "throwable_aoe",
        "WC 8 high-explosive grenade blasting up to 3 foes for 10d6 damage each.",
        weapon_class=8,
        damage_dice="10d6",
        aoe_max_targets=3,
    ),
    "fragmentation-grenade": _artifact_rule(
        "fragmentation-grenade",
        "Fragmentation Grenade",
        "throwable_aoe",
        "WC 8 shrapnel grenade blasting up to 3 foes for 5d6 damage each.",
        weapon_class=8,
        damage_dice="5d6",
        aoe_max_targets=3,
    ),
    "energy-grenade": _artifact_rule(
        "energy-grenade",
        "Energy Grenade",
        "throwable_aoe",
        "WC 8 destructive energy grenade dealing 12d6 damage (half vs AC 8-9) to up to 3 foes.",
        weapon_class=8,
        damage_dice="12d6",
        aoe_max_targets=3,
    ),
    "photon-grenade": _artifact_rule(
        "photon-grenade",
        "Photon Grenade",
        "throwable_aoe",
        "WC 8 lethal photon flash instantly killing up to 3 unshielded foes.",
        weapon_class=8,
        aoe_max_targets=3,
        instant_kill=True,
    ),
    "torc-grenade": _artifact_rule(
        "torc-grenade",
        "Torc Grenade",
        "throwable_aoe",
        "WC 8 disintegrator grenade vaporizing up to 3 unshielded targets in 15m radius.",
        weapon_class=8,
        aoe_max_targets=3,
        instant_kill=True,
    ),
    # --- Bombs & Missiles (16) ---
    "small-damage-pack": _artifact_rule(
        "small-damage-pack",
        "Small Damage Pack",
        "throwable_aoe",
        "WC 8 plastic explosive satchel dealing 6d6 damage to up to 3 foes.",
        weapon_class=8,
        damage_dice="6d6",
        aoe_max_targets=3,
    ),
    "concentrated-damage-pack": _artifact_rule(
        "concentrated-damage-pack",
        "Concentrated Damage Pack",
        "throwable_aoe",
        "WC 8 heavy plastic explosive pack dealing 10d6 damage to up to 3 foes.",
        weapon_class=8,
        damage_dice="10d6",
        aoe_max_targets=3,
    ),
    "fission-bomb": _artifact_rule(
        "fission-bomb",
        "Fission Bomb",
        "throwable_aoe",
        "WC 8 tactical nuclear charge dealing 200 HP plus intensity 15 radiation fallout.",
        weapon_class=8,
        damage_dice="200 HP",
        aoe_max_targets=3,
        radiation_intensity=15,
    ),
    "fusion-bomb": _artifact_rule(
        "fusion-bomb",
        "Fusion Bomb",
        "throwable_aoe",
        "WC 8 tactical fusion disc dealing 75 HP per target in a 50m blast radius.",
        weapon_class=8,
        damage_dice="75 HP",
        aoe_max_targets=3,
    ),
    "concussion-bomb": _artifact_rule(
        "concussion-bomb",
        "Concussion Bomb",
        "throwable_aoe",
        "WC 8 canister unleashing intensity 15 stun gas cloud (stuns up to 3 foes 3 turns).",
        weapon_class=8,
        aoe_max_targets=3,
        stun_turns=3,
        poison_intensity=15,
    ),
    "matter-bomb": _artifact_rule(
        "matter-bomb",
        "Matter Bomb",
        "throwable_aoe",
        "WC 8 disc explosive dealing 75 HP to up to 3 targets within 10m.",
        weapon_class=8,
        damage_dice="75 HP",
        aoe_max_targets=3,
    ),
    "negation-bomb": _artifact_rule(
        "negation-bomb",
        "Negation Bomb",
        "throwable_aoe",
        "WC 8 EMP/negation sphere draining energy cells, halving force fields, and halting robots.",
        weapon_class=8,
        aoe_max_targets=3,
        negation_effect=True,
    ),
    "neutron-bomb": _artifact_rule(
        "neutron-bomb",
        "Neutron Bomb",
        "throwable_aoe",
        "WC 8 neutron sphere dealing 100 HP and instant death to unshielded living creatures.",
        weapon_class=8,
        damage_dice="100 HP",
        aoe_max_targets=3,
        instant_kill=True,
    ),
    "trek-bomb": _artifact_rule(
        "trek-bomb",
        "Trek Bomb",
        "throwable_aoe",
        "WC 8 disintegrator box vaporizing unshielded targets (30 HP against force fields).",
        weapon_class=8,
        damage_dice="30 HP",
        aoe_max_targets=3,
        instant_kill=True,
    ),
    "mutation-bomb": _artifact_rule(
        "mutation-bomb",
        "Mutation Bomb",
        "throwable_aoe",
        "WC 8 mutagenic device: 01-60% mutational defect/debuff, 61-100% intensity 12 radiation.",
        weapon_class=8,
        aoe_max_targets=3,
        radiation_intensity=12,
        mutation_bomb=True,
    ),
    "micro-missile": _artifact_rule(
        "micro-missile",
        "Micro-Missile",
        "throwable_aoe",
        "WC 16 hand-launched micro-missile blasting up to 3 foes for 7d6 damage each.",
        weapon_class=16,
        damage_dice="7d6",
        aoe_max_targets=3,
    ),
    "mini-missile": _artifact_rule(
        "mini-missile",
        "Mini-Missile",
        "throwable_aoe",
        "WC 16 shoulder-launched warhead dealing 50 HP to up to 3 targets in 20m radius.",
        weapon_class=16,
        damage_dice="50 HP",
        aoe_max_targets=3,
    ),
    "surface-missile": _artifact_rule(
        "surface-missile",
        "Surface Missile",
        "throwable_aoe",
        "WC 16 heavy guided warhead dealing 150 HP to up to 3 targets in 100m blast radius.",
        weapon_class=16,
        damage_dice="150 HP",
        aoe_max_targets=3,
    ),
    "neutron-missile": _artifact_rule(
        "neutron-missile",
        "Neutron Missile",
        "throwable_aoe",
        "WC 16 neutron-warhead missile dealing 100 HP plus instant death to unshielded foes.",
        weapon_class=16,
        damage_dice="100 HP",
        aoe_max_targets=3,
        instant_kill=True,
    ),
    "negation-missile": _artifact_rule(
        "negation-missile",
        "Negation Missile",
        "throwable_aoe",
        "WC 16 negation-warhead missile draining energy sources and halving force fields.",
        weapon_class=16,
        aoe_max_targets=3,
        negation_effect=True,
    ),
    "fission-missile": _artifact_rule(
        "fission-missile",
        "Fission Missile",
        "throwable_aoe",
        "WC 16 nuclear warhead dealing 200 HP plus intensity 15 radiation fallout.",
        weapon_class=16,
        damage_dice="200 HP",
        aoe_max_targets=3,
        radiation_intensity=15,
    ),
    # --- Armor (10) ---
    "sheath-armor": _artifact_rule(
        "sheath-armor",
        "Sheath Armor",
        "armor",
        "AC 4 unpowered riot-control armor offering solid protection against primitive blows.",
        armor_class=4,
    ),
    "powered-plate-armor": _artifact_rule(
        "powered-plate-armor",
        "Powered Plate Armor",
        "armor",
        "AC 3 powered defensive plate suit with atomic-assisted 20m/turn movement.",
        armor_class=3,
    ),
    "powered-alloyed-plate-armor": _artifact_rule(
        "powered-alloyed-plate-armor",
        "Powered Alloyed Plate Armor",
        "armor",
        "AC 2 duralloy powered plate suit with 30m/turn locomotion and laser deflection.",
        armor_class=2,
    ),
    "plastic-armor": _artifact_rule(
        "plastic-armor",
        "Plastic Armor (Unpowered)",
        "armor",
        "AC 3 zero-encumbrance composite armor effective against energy beams.",
        armor_class=3,
    ),
    "energized-armor": _artifact_rule(
        "energized-armor",
        "Energized Armor",
        "armor",
        "AC 2 powered combat armor with 200m jet-assisted jumps.",
        armor_class=2,
    ),
    "inertia-armor": _artifact_rule(
        "inertia-armor",
        "Inertia Armor",
        "armor",
        "AC 2 powered armor with partial force field (halves damage up to 25 HP/turn; blocks radiation/black ray).",
        armor_class=2,
        force_field_per_turn=25,
    ),
    "powered-scout-armor": _artifact_rule(
        "powered-scout-armor",
        "Powered Scout Armor",
        "armor",
        "AC 2 offensive scout capsule with 20 HP/turn force field, medi-kit, and 250m flight.",
        armor_class=2,
        force_field_per_turn=20,
    ),
    "powered-battle-armor": _artifact_rule(
        "powered-battle-armor",
        "Powered Battle Armor",
        "armor",
        "AC 2 offensive armor with 30 HP/turn force field and built-in 8d6 hydraulic punch.",
        armor_class=2,
        force_field_per_turn=30,
        built_in_weapon={
            "id": "battle-armor-hydraulic-punch",
            "name": "Hydraulic Punch (Battle Armor)",
            "weapon_class": 5,
            "damage_dice": "8d6",
            "is_ranged": False,
            "is_powered": True,
        },
    ),
    "powered-attack-armor": _artifact_rule(
        "powered-attack-armor",
        "Powered Attack Armor",
        "armor",
        "AC 1 offensive armor with 40 HP/turn force field, 9d6 hydraulic punch, and built-in lasers/missiles.",
        armor_class=1,
        force_field_per_turn=40,
        built_in_weapon={
            "id": "attack-armor-hydraulic-punch",
            "name": "Hydraulic Punch (Attack Armor)",
            "weapon_class": 5,
            "damage_dice": "9d6",
            "is_ranged": False,
            "is_powered": True,
        },
    ),
    "powered-assault-armor": _artifact_rule(
        "powered-assault-armor",
        "Powered Assault Armor",
        "armor",
        "AC 1 heaviest offensive armor with 50 HP/turn force field, 9d6 hydraulic punch, and integrated arsenal.",
        armor_class=1,
        force_field_per_turn=50,
        built_in_weapon={
            "id": "assault-armor-hydraulic-punch",
            "name": "Hydraulic Punch (Assault Armor)",
            "weapon_class": 5,
            "damage_dice": "9d6",
            "is_ranged": False,
            "is_powered": True,
        },
    ),
    # --- Vehicles (8) ---
    "civilian-internal-combustion": _artifact_rule(
        "civilian-internal-combustion",
        "Civilian Internal Combustion",
        "non_combat",
        "Pre-Apocalypse wheeled transport; non-combat overland vehicle.",
    ),
    "military-alcohol-combustion": _artifact_rule(
        "military-alcohol-combustion",
        "Military Alcohol Combustion",
        "non_combat",
        "24th-century military ground carrier; non-combat overland vehicle.",
    ),
    "turbine-car": _artifact_rule(
        "turbine-car",
        "Turbine Car",
        "non_combat",
        "Fossil-fuel turbine passenger vehicle; non-combat transport.",
    ),
    "hover-car": _artifact_rule(
        "hover-car",
        "Hover Car",
        "non_combat",
        "Atomic air-cushion vehicle up to 300 kph; non-combat transport.",
    ),
    "flit-car": _artifact_rule(
        "flit-car",
        "Flit Car",
        "non_combat",
        "Anti-grav air/ground passenger craft; non-combat transport.",
    ),
    "environmental-car": _artifact_rule(
        "environmental-car",
        "Environmental Car",
        "non_combat",
        "All-environment land/air/sea/space craft; non-combat transport.",
    ),
    "bubble-car": _artifact_rule(
        "bubble-car",
        "Bubble Car",
        "non_combat",
        "Ultra-rare Mach 10 solar/anti-grav craft; non-combat transport.",
    ),
    "other-vehicle": _artifact_rule(
        "other-vehicle",
        "Other Vehicle",
        "non_combat",
        "Referee-determined ancient vehicle; non-combat transport.",
    ),
    # --- Miscellaneous Energy Devices (12) ---
    "portent": _artifact_rule(
        "portent",
        "Portent",
        "defensive_device",
        "Projects a portable 5d6 HP protective energy barrier until depleted.",
        barrier_dice="5d6",
    ),
    "energy-cloak": _artifact_rule(
        "energy-cloak",
        "Energy Cloak",
        "defensive_device",
        "Scintillating energy shroud immune to lasers and halving incoming energy damage.",
        energy_damage_reduction=0.5,
    ),
    "control-baton": _artifact_rule(
        "control-baton",
        "Control Baton",
        "non_combat",
        "Command baton detecting powered armor (1 km) and signaling robot authority.",
    ),
    "communication-sender": _artifact_rule(
        "communication-sender",
        "Communication Sender",
        "non_combat",
        "Short-range two-way radio/TV communicator (up to 100 km); non-combat.",
    ),
    "medi-kit": _artifact_rule(
        "medi-kit",
        "Medi-Kit",
        "medical_heal",
        "Computerized trauma unit restoring 3d6 HP in the field.",
        heal_dice="3d6",
    ),
    "anti-grav-sled": _artifact_rule(
        "anti-grav-sled",
        "Anti-Grav Sled",
        "non_combat",
        "Floating 25-ton cargo platform; non-combat hauling gear.",
    ),
    "uv-ir-goggles": _artifact_rule(
        "uv-ir-goggles",
        "Ultra-Violet & Infra-Red Goggles",
        "non_combat",
        "Thermal and UV detection goggles for scouting and night travel.",
    ),
    "chemical-energy-cell": _artifact_rule(
        "chemical-energy-cell",
        "Chemical Energy Cell",
        "non_combat",
        "Rechargeable battery powering ancient devices and pistols.",
    ),
    "solar-energy-cell": _artifact_rule(
        "solar-energy-cell",
        "Solar Energy Cell",
        "non_combat",
        "Solar-recharging power cell for light energy equipment.",
    ),
    "hydrogen-energy-cell": _artifact_rule(
        "hydrogen-energy-cell",
        "Hydrogen Energy Cell",
        "non_combat",
        "Long-shelf-life high-output battery for lasers, blasters, and vibro weapons.",
    ),
    "atomic-energy-cell": _artifact_rule(
        "atomic-energy-cell",
        "Atomic Energy Cell",
        "non_combat",
        "12 kg nuclear power cell fueling powered armor and fusion rifles.",
    ),
    "energy-cell-charger": _artifact_rule(
        "energy-cell-charger",
        "Energy Cell Charger",
        "non_combat",
        "Recharges chemical and hydrogen cells when linked to broadcast/line power.",
    ),
    # --- Medical Equipment (12) ---
    "pain-reducer": _artifact_rule(
        "pain-reducer",
        "Pain Reducer",
        "medical_buff",
        "Deadens combat shock for 4 hours, reducing incoming hit damage by 2 HP.",
        damage_reduction=2,
    ),
    "mind-booster": _artifact_rule(
        "mind-booster",
        "Mind Booster",
        "medical_buff",
        "Psychic stimulant granting +4 Mental Strength for combat (rest required after).",
        ms_bonus=4,
    ),
    "sustenance-dose": _artifact_rule(
        "sustenance-dose",
        "Sustenance Dose",
        "non_combat",
        "Provides 24 hours of complete nutrition; non-combat field ration.",
    ),
    "interra-shot": _artifact_rule(
        "interra-shot",
        "Interra Shot",
        "non_combat",
        "Truth serum for 10-minute interrogation; non-combat.",
    ),
    "stim-dose": _artifact_rule(
        "stim-dose",
        "Stim Dose",
        "medical_buff",
        "Combat stimulant granting +3 Physical Strength and +1 Dexterity for 1 hour.",
        ps_bonus=3,
        dx_bonus=1,
    ),
    "cur-in-dose": _artifact_rule(
        "cur-in-dose",
        "Cur-In Dose",
        "medical_cure",
        "Universal miracle antidote curing paralysis, poison, and active bleeding.",
        cures_conditions=["paralyzed", "poisoned", "bleeding"],
    ),
    "suggestion-change": _artifact_rule(
        "suggestion-change",
        "Suggestion Change",
        "non_combat",
        "Hypnotic compliance drug lasting up to 4 hours; non-combat.",
    ),
    "accelera-dose": _artifact_rule(
        "accelera-dose",
        "Accelera Dose",
        "medical_heal",
        "Rapid cellular healing injector restoring 1d10 lost hit points.",
        heal_dice="1d10",
    ),
    "anti-radiation-serum": _artifact_rule(
        "anti-radiation-serum",
        "Anti-Radiation Serum",
        "medical_cure",
        "Purges radiation sickness immediately and grants radiation immunity for the encounter.",
        cures_conditions=["irradiated"],
        radiation_immune=True,
    ),
    "rejuv-chamber": _artifact_rule(
        "rejuv-chamber",
        "Rejuv-Chamber",
        "non_combat",
        "Stationary hospital iron-lung apparatus restoring HP outside combat.",
    ),
    "stasis-chamber": _artifact_rule(
        "stasis-chamber",
        "Stasis Chamber",
        "non_combat",
        "Stationary hospital suspended-animation pod; non-combat.",
    ),
    "life-ray": _artifact_rule(
        "life-ray",
        "Life Ray",
        "non_combat",
        "Stationary pre-war resurrection apparatus usable within 24 hours of death.",
    ),
}


# ---------------------------------------------------------------------------
# 4. Common Primitive Combat Gear (1978 Gamma World 1E)
# ---------------------------------------------------------------------------

COMMON_GEAR_COMBAT_RULES: dict[str, dict[str, Any]] = {
    "club": _artifact_rule("club", "Club", "weapon", "WC 1 primitive blunt club (1d6).", weapon_class=1, damage_dice="1d6"),
    "dagger": _artifact_rule("dagger", "Dagger", "weapon", "WC 2 light blade (1d4; throwable 20m).", weapon_class=2, damage_dice="1d4"),
    "spear": _artifact_rule("spear", "Spear", "weapon", "WC 1 pole spear (1d6; throwable 20m).", weapon_class=1, damage_dice="1d6"),
    "short-sword": _artifact_rule("short-sword", "Short Sword", "weapon", "WC 3 quick thrusting blade (1d6).", weapon_class=3, damage_dice="1d6"),
    "long-sword": _artifact_rule("long-sword", "Long Sword", "weapon", "WC 3 cut-and-thrust blade (1d8 / 1d12 vs large).", weapon_class=3, damage_dice="1d8"),
    "two-handed-sword": _artifact_rule("two-handed-sword", "Two-Handed Sword", "weapon", "WC 3 heavy greatsword (1d10 / 3d6 vs large).", weapon_class=3, damage_dice="1d10"),
    "battle-axe": _artifact_rule("battle-axe", "Battle Axe", "weapon", "WC 2 heavy cleaving axe (1d8).", weapon_class=2, damage_dice="1d8"),
    "hand-axe": _artifact_rule("hand-axe", "Hand Axe", "weapon", "WC 2 hatchet (1d6; throwable 20m).", weapon_class=2, damage_dice="1d6"),
    "mace": _artifact_rule("mace", "Mace", "weapon", "WC 1 flanged mace (1d6+1).", weapon_class=1, damage_dice="1d6+1"),
    "flail": _artifact_rule("flail", "Flail", "weapon", "WC 2 chained flail (1d6+1).", weapon_class=2, damage_dice="1d6+1"),
    "morning-star": _artifact_rule("morning-star", "Morning Star", "weapon", "WC 2 spiked club (2d4).", weapon_class=2, damage_dice="2d4"),
    "pole-arms": _artifact_rule("pole-arms", "Pole Arms", "weapon", "WC 3 long-reach halberd/glaive (1d8 / 1d12 vs large).", weapon_class=3, damage_dice="1d8"),
    "javelin": _artifact_rule("javelin", "Javelin", "weapon", "WC 8 thrown light spear (1d6; 40m range).", weapon_class=8, damage_dice="1d6"),
    "bow": _artifact_rule("bow", "Bow", "weapon", "WC 9 wasteland bow firing arrows (1d6; 100m range).", weapon_class=9, damage_dice="1d6"),
    "crossbow": _artifact_rule("crossbow", "Crossbow", "weapon", "WC 9 mechanical crossbow firing bolts (1d4+1; 120m range).", weapon_class=9, damage_dice="1d4+1"),
    "sling": _artifact_rule("sling", "Sling", "weapon", "WC 9 leather sling hurling stones (1d4; 80m range).", weapon_class=9, damage_dice="1d4"),
    "furs-or-skins": _artifact_rule("furs-or-skins", "Furs or Skins", "armor", "AC 8 primitive hide wraps.", armor_class=8),
    "cured-hide-armor": _artifact_rule("cured-hide-armor", "Cured Hide / Plant Fiber Armor", "armor", "AC 6 tough wasteland hide armor.", armor_class=6),
    "sheath-metal-armor": _artifact_rule("sheath-metal-armor", "Sheath / Piece Metal Armor", "armor", "AC 4 hammered metal plate armor.", armor_class=4),
    "shield": _artifact_rule("shield", "Shield", "defensive_device", "Improves Armor Class by -1 (minimum AC 1)."),
    "oil-flask": _artifact_rule(
        "oil-flask",
        "Oil Flask",
        "throwable_single",
        "WC 8 thrown burning oil flask dealing 2d6 fire damage to a single target.",
        weapon_class=8,
        damage_dice="2d6",
        aoe_max_targets=1,
    ),
}


# ---------------------------------------------------------------------------
# 1b. 1978 Vegetable / Plant Mutation Combat Rules (data/plant_mutations.json)
# ---------------------------------------------------------------------------

PLANT_MUTATION_COMBAT_RULES: dict[str, dict[str, Any]] = {
    "adaptation": _phys_rule(
        "Adaptation",
        "active_buff",
        "Hardens tissues to raise a 15 HP adaptive barrier (1/encounter).",
        attack_type="special",
        flavor_kind="density",
        barrier_hp=15,
        uses_per_encounter=1,
        badge_label="Adaptation (15 HP Barrier)",
        badge_tone="barrier",
    ),
    "aromatic powers": _phys_rule(
        "Aromatic Powers",
        "active_attack",
        "Emits intoxicating scent (Intensity 8 allure/stun, 1 round stun).",
        attack_type="ranged",
        flavor_kind="gas",
        poison_intensity=8,
        stuns_target_turns=1,
        uses_per_encounter=None,
    ),
    "attraction odor": _phys_rule(
        "Attraction Odor",
        "defect",
        "Gives off a sweet scent attracting wasteland herbivores and grazers.",
        badge_label="Attraction Odor (Draws Herbivores)",
        badge_tone="danger",
    ),
    "bacterial symbiosis": _phys_rule(
        "Bacterial Symbiosis",
        "active_attack",
        "Toxic melee strike carrying epidermal bacteria (1d8 + Intensity 8 poison).",
        damage_dice="1d8",
        attack_type="melee",
        flavor_kind="acid",
        poison_intensity=8,
        uses_per_encounter=None,
    ),
    "barbed leaves": _phys_rule(
        "Barbed Leaves",
        "active_attack",
        "Lashes out with hooked 2.5 cm barbs (1d6+1 slashing damage).",
        damage_dice="1d6+1",
        attack_type="melee",
        flavor_kind="generic",
        uses_per_encounter=None,
    ),
    "berries": _phys_rule(
        "Berries",
        "active_heal",
        "Consumes ripe medicinal berries to restore 1d6+2 HP (1/encounter).",
        attack_type="special",
        flavor_kind="generic",
        heal_dice="1d6+2",
        uses_per_encounter=1,
        badge_label="Berries (Heal 1d6+2)",
        badge_tone="ok",
    ),
    "boring tendrils": _phys_rule(
        "Boring Tendrils",
        "active_attack",
        "Acid-abrasive tendrils bore into armor and flesh (1d8 damage).",
        damage_dice="1d8",
        attack_type="melee",
        flavor_kind="acid",
        uses_per_encounter=None,
    ),
    "carnivorous jaws": _phys_rule(
        "Carnivorous Jaws",
        "active_attack",
        "Snaps serrated flytrap jaws in melee for 2d6 physical bite damage.",
        damage_dice="2d6",
        attack_type="melee",
        flavor_kind="bite",
        uses_per_encounter=None,
    ),
    "contact poison sap": _phys_rule(
        "Contact Poison Sap",
        "active_attack",
        "Whips toxic sap across a target (1d4 + Intensity 10 contact poison).",
        damage_dice="1d4",
        attack_type="melee",
        flavor_kind="acid",
        poison_intensity=10,
        uses_per_encounter=None,
    ),
    "daylight stasis": _phys_rule(
        "Daylight Stasis",
        "defect",
        "Sluggish in bright midday glare; prefers shaded ruins or dusk marches.",
        badge_label="Daylight Stasis",
        badge_tone="danger",
    ),
    "dissolving juices": _phys_rule(
        "Dissolving Juices",
        "active_attack",
        "Sprays caustic digestive sap at short range for 2d6 acid damage.",
        damage_dice="2d6",
        attack_type="ranged",
        flavor_kind="acid",
        uses_per_encounter=None,
    ),
    "electrical generation": _phys_rule(
        "Electrical Generation",
        "active_attack",
        "Discharges a vine-borne 3d6 electrical shock in melee.",
        damage_dice="3d6",
        attack_type="melee",
        flavor_kind="electrical",
        uses_per_encounter=None,
    ),
    "explosive and/or radiated fruit or seeds": _phys_rule(
        "Explosive and/or Radiated Fruit or Seeds",
        "active_attack",
        "Hurls volatile seed pods (3d6 ranged AoE burst, 2-round cooldown).",
        damage_dice="3d6",
        attack_type="area",
        flavor_kind="heat",
        hits_all_enemies=True,
        cooldown_turns=2,
        uses_per_encounter=None,
    ),
    "heat generation": _phys_rule(
        "Heat Generation",
        "active_attack",
        "Casts searing 4d6 heat beams from floral organs (15m, every 3 turns).",
        damage_dice="4d6",
        attack_type="ranged",
        flavor_kind="heat",
        cooldown_turns=3,
        uses_per_encounter=None,
    ),
    "low fertility": _phys_rule(
        "Low Fertility",
        "defect",
        "Rare genetic stock; struggles to sprout offspring across the wasteland.",
        badge_label="Low Fertility",
        badge_tone="danger",
    ),
    "mobility": _phys_rule(
        "Mobility",
        "active_attack",
        "Sweeps roots and vines to lash and entangle a foe (1d6 + 1 round stun).",
        damage_dice="1d6",
        attack_type="melee",
        flavor_kind="tentacle",
        stuns_target_turns=1,
        uses_per_encounter=None,
    ),
    "parasitic attachment": _phys_rule(
        "Parasitic Attachment",
        "active_attack",
        "Drives neural tendrils into a foe (1d6 + 1 round stagger).",
        damage_dice="1d6",
        attack_type="melee",
        flavor_kind="tentacle",
        stuns_target_turns=1,
        uses_per_encounter=None,
    ),
    "physical reflection": _phys_rule(
        "Physical Reflection",
        "passive",
        "Reflective bark bounces intense energy attacks (lasers, heat, radiation) away.",
        reflects_energy=True,
        badge_label="Physical Reflection (Reflects Energy)",
        badge_tone="barrier",
    ),
    "poison throwing thorns": _phys_rule(
        "Poison Throwing Thorns",
        "active_attack",
        "Launches envenomed dart thorns (1d6 damage + Intensity 10 poison).",
        damage_dice="1d6",
        attack_type="ranged",
        flavor_kind="quills",
        poison_intensity=10,
        uses_per_encounter=None,
    ),
    "poison vines": _phys_rule(
        "Poison Vines",
        "active_attack",
        "Barbed vine lash dealing 1d6 damage + Intensity 10 poison.",
        damage_dice="1d6",
        attack_type="melee",
        flavor_kind="tentacle",
        poison_intensity=10,
        uses_per_encounter=None,
    ),
    "radiated plant fiber": _phys_rule(
        "Radiated Plant Fiber",
        "active_attack",
        "Pulses radioactive fiber energy (3d4-intensity radiation blast, every 4 turns).",
        attack_type="ranged",
        flavor_kind="radiation",
        radiation_intensity=9,
        radiation_random=True,
        cooldown_turns=4,
        uses_per_encounter=None,
    ),
    "razor-edged leaves": _phys_rule(
        "Razor-edged Leaves",
        "active_attack",
        "Slashes foes with honed razor fronds for 2d4+1 damage.",
        damage_dice="2d4+1",
        attack_type="melee",
        flavor_kind="generic",
        uses_per_encounter=None,
    ),
    "regeneration": _phys_rule(
        "Regeneration",
        "active_heal",
        "Channel rapid botanical growth to heal 2d6 HP (1/encounter).",
        attack_type="special",
        flavor_kind="generic",
        heal_dice="2d6",
        uses_per_encounter=1,
        badge_label="Regeneration (Heal 2d6)",
        badge_tone="ok",
    ),
    "saw-edged leaves": _phys_rule(
        "Saw-edged Leaves",
        "active_attack",
        "Rakes enemies with toothed branches for 1d6+1 slashing damage.",
        damage_dice="1d6+1",
        attack_type="melee",
        flavor_kind="generic",
        uses_per_encounter=None,
    ),
    "sonic attack ability": _phys_rule(
        "Sonic Attack Ability",
        "active_attack",
        "Emits a 10m-radius 3d6 sonic shriek hitting all foes (every 4 turns).",
        damage_dice="3d6",
        attack_type="area",
        flavor_kind="sonic",
        hits_all_enemies=True,
        cooldown_turns=4,
        uses_per_encounter=None,
    ),
    "spore cloud and/or shooting seeds": _phys_rule(
        "Spore Cloud and/or Shooting Seeds",
        "active_attack",
        "Bursts blinding choking spores across all foes (2 rounds -2 To-Hit / 1 round stun).",
        attack_type="area",
        flavor_kind="gas",
        stuns_target_turns=1,
        tear_gas_turns=2,
        hits_all_enemies=True,
        uses_per_encounter=None,
    ),
    "squeeze vines/roots": _phys_rule(
        "Squeeze Vines/Roots",
        "active_attack",
        "Coils heavy crushing vines around target (1d6 + 1 round stun).",
        damage_dice="1d6",
        attack_type="melee",
        flavor_kind="tentacle",
        stuns_target_turns=1,
        uses_per_encounter=None,
    ),
    "tangle vines": _phys_rule(
        "Tangle Vines",
        "active_attack",
        "Ensnares footing with creeping vines (1d6 + 1 round stun).",
        damage_dice="1d6",
        attack_type="melee",
        flavor_kind="tentacle",
        stuns_target_turns=1,
        uses_per_encounter=None,
    ),
    "temperature sensitivity": _phys_rule(
        "Temperature Sensitivity",
        "defect",
        "Suffers extra heat, cold, and energy weapon trauma.",
        badge_label="Temperature Sensitivity",
        badge_tone="danger",
    ),
    "texture change": _phys_rule(
        "Texture Change",
        "passive",
        "Scaled or metallic-plated bark grants natural AC 6.",
        natural_ac=6,
        badge_label="Texture Change (Base AC 6)",
        badge_tone="barrier",
    ),
    "thorns/spines": _phys_rule(
        "Thorns/Spines",
        "active_attack",
        "Whips 30 cm spikes in melee for 1d6+1 piercing damage.",
        damage_dice="1d6+1",
        attack_type="melee",
        flavor_kind="quills",
        uses_per_encounter=None,
    ),
    "throwing thorns": _phys_rule(
        "Throwing Thorns",
        "active_attack",
        "Fires dart thorns up to 10m for 1d6 damage (3 volleys/encounter).",
        damage_dice="1d6",
        attack_type="ranged",
        flavor_kind="quills",
        uses_per_encounter=3,
    ),
}

_PLANT_ALIASES: dict[str, str] = {
    "explosive fruit": "explosive and/or radiated fruit or seeds",
    "explosive seeds": "explosive and/or radiated fruit or seeds",
    "poison thorns": "poison throwing thorns",
    "razor leaves": "razor-edged leaves",
    "saw leaves": "saw-edged leaves",
    "thorns": "thorns/spines",
    "spines": "thorns/spines",
    "spore cloud": "spore cloud and/or shooting seeds",
    "shooting seeds": "spore cloud and/or shooting seeds",
    "vines": "squeeze vines/roots",
    "squeeze vines": "squeeze vines/roots",
    "tentacles": "squeeze vines/roots",
    "edible fruit": "berries",
    "sonic blast": "sonic attack ability",
    "radiating eyes": "radiated plant fiber",
}

_PHYSICAL_ALIASES: dict[str, str] = {
    "gas generation": "gas generation - musk",
    "gas generation musk": "gas generation - musk",
    "quills": "quills/spines",
    "spines": "quills/spines",
    "quills spines": "quills/spines",
    "sonic attack": "sonic attack ability",
    "radiating eyes": "radiated eyes",
    "cold generation": "heat generation",
}

_MENTAL_ALIASES: dict[str, str] = {
    "anti reflection": "anti-reflection",
    "de evolution": "de-evolution",
    "deevolution": "de-evolution",
    "density control others": "density control (others)",
    "radar sonar": "radar/sonar",
    "radar": "radar/sonar",
    "sonar": "radar/sonar",
    "force field": "force field generation",
    "death field": "death field generation",
}

_ARTIFACT_ALIASES: dict[str, str] = {
    "frag grenade": "fragmentation-grenade",
    "chem grenade": "chemical-explosive-grenade",
    "chemical grenade": "chemical-explosive-grenade",
    "gas grenade": "tear-gas-grenade",
    "poison gas grenade": "poisonous-gas-grenade",
    "medikit": "medi-kit",
    "medi kit": "medi-kit",
    "stim": "stim-dose",
    "stim dose": "stim-dose",
    "accelera": "accelera-dose",
    "cur in dose": "cur-in-dose",
    "curin dose": "cur-in-dose",
    "anti radiation serum": "anti-radiation-serum",
    "antirad serum": "anti-radiation-serum",
    "blaster": "mark-v-blaster",
    "mk v blaster": "mark-v-blaster",
    "blaster rifle": "mark-vii-blaster-rifle",
    "mk vii blaster": "mark-vii-blaster-rifle",
    "mk vii blaster rifle": "mark-vii-blaster-rifle",
    "black ray": "black-ray-gun",
    "vibroblade": "vibro-blade",
    "vibrodagger": "vibro-dagger",
    "plastic armor": "plastic-armor",
    "uv ir goggles": "uv-ir-goggles",
    "ultra violet infra red goggles": "uv-ir-goggles",
}

_ARTIFACT_NAME_INDEX: dict[str, str] = {}
for _aid, _arule in ARTIFACT_COMBAT_RULES.items():
    _ARTIFACT_NAME_INDEX[_aid] = _aid
    _ARTIFACT_NAME_INDEX[_normalize_key(_arule["name"])] = _aid
    _ARTIFACT_NAME_INDEX[_normalize_slug(_arule["name"])] = _aid
    _stripped = _PAREN_STRIP_RE.sub("", _arule["name"]).strip()
    if _stripped:
        _ARTIFACT_NAME_INDEX[_normalize_key(_stripped)] = _aid
        _ARTIFACT_NAME_INDEX[_normalize_slug(_stripped)] = _aid


# ---------------------------------------------------------------------------
# 5. Public Lookup & Modifier Aggregation Helpers
# ---------------------------------------------------------------------------


def get_plant_mutation_rule(name: str) -> dict[str, Any] | None:
    """Look up combat rules for a 1978 vegetable/plant mutation by name or alias."""
    raw = str(name or "").strip()
    if not raw:
        return None
    key = _normalize_key(raw)
    if key in PLANT_MUTATION_COMBAT_RULES:
        return copy.deepcopy(PLANT_MUTATION_COMBAT_RULES[key])

    simplified = _NON_ALNUM_RE.sub(" ", key).strip()
    alias_target = _PLANT_ALIASES.get(key) or _PLANT_ALIASES.get(simplified)
    if alias_target and alias_target in PLANT_MUTATION_COMBAT_RULES:
        return copy.deepcopy(PLANT_MUTATION_COMBAT_RULES[alias_target])

    for rule_key, rule in PLANT_MUTATION_COMBAT_RULES.items():
        if _NON_ALNUM_RE.sub(" ", rule_key).strip() == simplified:
            return copy.deepcopy(rule)
    return None


def get_mutation_combat_rule(
    name: str,
    category: MutationCategory | str | None = None,
) -> dict[str, Any]:
    """Look up combat rules for a physical or plant mutation, checking both pools safely."""
    cat_val = (
        category.value
        if isinstance(category, MutationCategory)
        else str(category or "")
    ).strip().lower()
    if cat_val == "plant":
        plant_rule = get_plant_mutation_rule(name)
        if plant_rule is not None:
            return plant_rule
        return get_physical_mutation_rule(name)

    phys_rule = get_physical_mutation_rule(name)
    if phys_rule.get("kind") != "non_combat" or phys_rule.get("summary") != "No specialized arena combat effect.":
        return phys_rule
    plant_fallback = get_plant_mutation_rule(name)
    if plant_fallback is not None:
        return plant_fallback
    return phys_rule


def get_physical_mutation_rule(name: str) -> dict[str, Any]:
    """Look up combat rules for a 1E physical mutation by name."""
    raw = str(name or "").strip()
    key = _normalize_key(raw)
    if key in PHYSICAL_MUTATION_COMBAT_RULES:
        return copy.deepcopy(PHYSICAL_MUTATION_COMBAT_RULES[key])

    simplified = _NON_ALNUM_RE.sub(" ", key).strip()
    alias_target = _PHYSICAL_ALIASES.get(key) or _PHYSICAL_ALIASES.get(simplified)
    if alias_target and alias_target in PHYSICAL_MUTATION_COMBAT_RULES:
        return copy.deepcopy(PHYSICAL_MUTATION_COMBAT_RULES[alias_target])

    for rule_key, rule in PHYSICAL_MUTATION_COMBAT_RULES.items():
        if _NON_ALNUM_RE.sub(" ", rule_key).strip() == simplified:
            return copy.deepcopy(rule)

    return _phys_rule(
        raw or "Unknown Physical Mutation",
        "non_combat",
        "No specialized arena combat effect.",
    )


def get_mental_mutation_rule(name: str) -> dict[str, Any]:
    """Look up combat rules for a 1E mental mutation by name."""
    raw = str(name or "").strip()
    key = _normalize_key(raw)
    if key in MENTAL_MUTATION_COMBAT_RULES:
        return copy.deepcopy(MENTAL_MUTATION_COMBAT_RULES[key])

    simplified = _NON_ALNUM_RE.sub(" ", key).strip()
    alias_target = _MENTAL_ALIASES.get(key) or _MENTAL_ALIASES.get(simplified)
    if alias_target and alias_target in MENTAL_MUTATION_COMBAT_RULES:
        return copy.deepcopy(MENTAL_MUTATION_COMBAT_RULES[alias_target])

    for rule_key, rule in MENTAL_MUTATION_COMBAT_RULES.items():
        if _NON_ALNUM_RE.sub(" ", rule_key).strip() == simplified:
            return copy.deepcopy(rule)

    return _ment_rule(
        raw or "Unknown Mental Mutation",
        "non_combat",
        "No specialized arena combat effect.",
    )


def get_artifact_combat_rule(identifier: str) -> dict[str, Any] | None:
    """Look up combat rules for an artifact by ID, canonical name, or common alias."""
    raw = str(identifier or "").strip()
    if not raw:
        return None

    key = _normalize_key(raw)
    slug = _normalize_slug(raw)
    simplified = _NON_ALNUM_RE.sub(" ", key).strip()
    stripped_key = _normalize_key(_PAREN_STRIP_RE.sub("", raw))
    stripped_slug = _normalize_slug(_PAREN_STRIP_RE.sub("", raw))

    for candidate in (key, slug, stripped_key, stripped_slug):
        if candidate in ARTIFACT_COMBAT_RULES:
            return copy.deepcopy(ARTIFACT_COMBAT_RULES[candidate])
        mapped = _ARTIFACT_NAME_INDEX.get(candidate)
        if mapped:
            return copy.deepcopy(ARTIFACT_COMBAT_RULES[mapped])

    alias = _ARTIFACT_ALIASES.get(key) or _ARTIFACT_ALIASES.get(simplified)
    if alias and alias in ARTIFACT_COMBAT_RULES:
        return copy.deepcopy(ARTIFACT_COMBAT_RULES[alias])

    return None


def get_common_gear_combat_rule(identifier: str) -> dict[str, Any] | None:
    """Look up combat rules for common primitive weapons, armor, or field gear."""
    raw = str(identifier or "").strip()
    if not raw:
        return None
    slug = _normalize_slug(raw)
    if slug in COMMON_GEAR_COMBAT_RULES:
        return copy.deepcopy(COMMON_GEAR_COMBAT_RULES[slug])
    stripped_slug = _normalize_slug(_PAREN_STRIP_RE.sub("", raw))
    if stripped_slug in COMMON_GEAR_COMBAT_RULES:
        return copy.deepcopy(COMMON_GEAR_COMBAT_RULES[stripped_slug])
    return None


def get_equipped_armor_energy_absorption(equipped_armor: Any) -> int:
    """Return per-turn energy absorption HP for equipped powered armor (1E force field armors)."""
    if equipped_armor is None:
        return 0
    if isinstance(equipped_armor, dict):
        is_powered = bool(equipped_armor.get("is_powered", False))
        armor_id = str(equipped_armor.get("id") or "")
        armor_name = str(equipped_armor.get("name") or "")
    else:
        is_powered = bool(getattr(equipped_armor, "is_powered", False))
        armor_id = str(getattr(equipped_armor, "id", "") or "")
        armor_name = str(getattr(equipped_armor, "name", "") or "")
    if not is_powered:
        return 0
    rule = get_artifact_combat_rule(armor_id) or get_artifact_combat_rule(armor_name)
    if not rule:
        return 0
    return max(0, int(rule.get("energy_absorption_per_turn") or rule.get("force_field_per_turn") or 0))


def _mutation_name(entry: MutationEntry | dict[str, Any] | str) -> str:
    if isinstance(entry, str):
        return entry.strip()
    if isinstance(entry, MutationEntry):
        return entry.name.strip()
    return str(entry.get("name", "")).strip()


def compute_character_combat_modifiers(character: CharacterSheet) -> dict[str, Any]:
    """Aggregate all 1E physical and mental mutation combat modifiers for a character."""
    base_ms = int(character.attributes.mental_strength)
    ms_override: int | None = None
    ms_bonus = 0

    ac_bonus = 0
    to_hit_mod = 0
    ranged_to_hit_mod = 0
    melee_damage_bonus_dice: list[str] = []
    weapon_damage_bonus_dice: list[str] = []
    melee_damage_flat = 0
    damage_per_die_bonus = 0
    incoming_damage_mult = 1.0

    has_total_carapace = False
    has_physical_reflection = False
    has_mental_reflection = False
    has_hemophilia = False
    has_no_poison_resistance = False
    has_anti_reflection = False
    has_intuition = False
    regen_per_turn = 0
    initiative_bonus = 0

    active_physical_powers: list[dict[str, Any]] = []
    active_mental_powers: list[dict[str, Any]] = []
    passive_badges: list[dict[str, str]] = []
    non_combat_mutations: list[str] = []

    seen_phys: set[str] = set()
    for mut in character.physical_mutations:
        m_name = _mutation_name(mut)
        if not m_name:
            continue
        m_cat = (
            mut.category
            if isinstance(mut, MutationEntry)
            else (mut.get("category") if isinstance(mut, dict) else None)
        )
        rule = get_mutation_combat_rule(m_name, category=m_cat)
        canon = rule["name"]
        if canon in seen_phys:
            continue
        seen_phys.add(canon)

        kind = rule["kind"]
        if rule["combat_usable"]:
            active_physical_powers.append(
                {
                    "name": canon,
                    "kind": kind,
                    "summary": rule["summary"],
                    "rule": rule,
                }
            )
        elif kind == "non_combat":
            non_combat_mutations.append(canon)
        else:
            # Passive or defect physical mutation
            ac_bonus += int(rule["ac_bonus"])
            to_hit_mod += int(rule["to_hit_mod"])
            ranged_to_hit_mod += int(rule["ranged_to_hit_mod"])
            if rule["melee_damage_bonus_dice"]:
                melee_damage_bonus_dice.append(str(rule["melee_damage_bonus_dice"]))
            if rule["weapon_damage_bonus_dice"]:
                weapon_damage_bonus_dice.append(str(rule["weapon_damage_bonus_dice"]))
            melee_damage_flat += int(rule["melee_damage_flat"])
            incoming_damage_mult *= float(rule["incoming_damage_mult"])
            regen_per_turn += int(rule["regen_per_turn"])
            initiative_bonus += int(rule["initiative_bonus"])

            if canon.lower() == "total carapace":
                has_total_carapace = True
            if rule["reflects_energy"]:
                has_physical_reflection = True
            if rule["bleed_on_hit"]:
                has_hemophilia = True
            if rule["no_poison_resistance"]:
                has_no_poison_resistance = True

            passive_badges.append(
                {
                    "label": str(rule["badge_label"]),
                    "tone": str(rule["badge_tone"]),
                    "detail": str(rule["summary"]),
                }
            )

    seen_ment: set[str] = set()
    for mut in character.mental_mutations:
        m_name = _mutation_name(mut)
        if not m_name:
            continue
        rule = get_mental_mutation_rule(m_name)
        canon = rule["name"]
        if canon in seen_ment:
            continue
        seen_ment.add(canon)

        kind = rule["kind"]
        if rule["combat_usable"]:
            active_mental_powers.append(
                {
                    "name": canon,
                    "kind": kind,
                    "summary": rule["summary"],
                    "rule": rule,
                }
            )
        elif kind == "non_combat":
            non_combat_mutations.append(canon)
        else:
            # Passive or defect mental mutation
            if rule["ms_override"] is not None:
                ms_override = (
                    int(rule["ms_override"])
                    if ms_override is None
                    else min(ms_override, int(rule["ms_override"]))
                )
            ms_bonus += int(rule["ms_bonus"])
            to_hit_mod += int(rule["to_hit_mod"])
            damage_per_die_bonus += int(rule["damage_per_die_bonus"])
            if rule["weapon_damage_bonus_dice"]:
                weapon_damage_bonus_dice.append(str(rule["weapon_damage_bonus_dice"]))
            incoming_damage_mult *= float(rule["incoming_damage_mult"])
            initiative_bonus += int(rule["initiative_bonus"])

            if rule["reflects_mental"]:
                has_mental_reflection = True
            if float(rule["backfire_chance"]) > 0.0:
                has_anti_reflection = True
            if canon.lower() == "intuition":
                has_intuition = True

            passive_badges.append(
                {
                    "label": str(rule["badge_label"]),
                    "tone": str(rule["badge_tone"]),
                    "detail": str(rule["summary"]),
                }
            )

    effective_base_ms = ms_override if ms_override is not None else base_ms
    effective_ms = max(3, min(18, effective_base_ms + ms_bonus))

    xp_to_hit_bonus = int(getattr(character, "xp_to_hit_bonus", 0) or 0)
    xp_non_energy_dmg_per_die = int(getattr(character, "xp_non_energy_dmg_per_die", 0) or 0)
    if xp_to_hit_bonus > 0:
        passive_badges.append(
            {
                "label": f"XP Veteran (+{xp_to_hit_bonus} Hit)",
                "tone": "gold",
                "detail": "Permanent 1978 Experience Bonus Matrix combat to-hit bonus.",
            }
        )
    if xp_non_energy_dmg_per_die > 0:
        passive_badges.append(
            {
                "label": f"XP Veteran (+{xp_non_energy_dmg_per_die}/Die Non-Energy)",
                "tone": "gold",
                "detail": "Permanent 1978 Experience Bonus Matrix non-energy weapon damage bonus.",
            }
        )

    energy_absorption_per_turn = get_equipped_armor_energy_absorption(
        getattr(character, "equipped_armor", None)
    )
    if energy_absorption_per_turn > 0:
        passive_badges.append(
            {
                "label": f"Powered Armor Field ({energy_absorption_per_turn} Energy/Turn)",
                "tone": "barrier",
                "detail": (
                    f"Equipped powered armor absorbs up to {energy_absorption_per_turn} HP of "
                    "energy damage per melee turn before Force Field or HP."
                ),
            }
        )

    return {
        "effective_ms": effective_ms,
        "ac_bonus": ac_bonus,
        "to_hit_mod": to_hit_mod,
        "ranged_to_hit_mod": ranged_to_hit_mod,
        "xp_to_hit_bonus": xp_to_hit_bonus,
        "xp_non_energy_dmg_per_die": xp_non_energy_dmg_per_die,
        "melee_damage_bonus_dice": melee_damage_bonus_dice,
        "weapon_damage_bonus_dice": weapon_damage_bonus_dice,
        "melee_damage_flat": melee_damage_flat,
        "damage_per_die_bonus": damage_per_die_bonus,
        "incoming_damage_mult": incoming_damage_mult,
        "energy_absorption_per_turn": energy_absorption_per_turn,
        "has_total_carapace": has_total_carapace,
        "has_physical_reflection": has_physical_reflection,
        "has_mental_reflection": has_mental_reflection,
        "has_hemophilia": has_hemophilia,
        "has_no_poison_resistance": has_no_poison_resistance,
        "has_anti_reflection": has_anti_reflection,
        "has_intuition": has_intuition,
        "regen_per_turn": regen_per_turn,
        "initiative_bonus": initiative_bonus,
        "active_physical_powers": active_physical_powers,
        "active_mental_powers": active_mental_powers,
        "passive_badges": passive_badges,
        "non_combat_mutations": non_combat_mutations,
    }
