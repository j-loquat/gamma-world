"""Field Gear & Utility Mutation Activation + Rogue Robot Hijacking engine.

Pure Python rules module (zero FastAPI imports). All public functions accept an
injectable ``random.Random`` instance and return ``(result_dict, updated_character)``
without mutating the caller's ``CharacterSheet``.
"""

from __future__ import annotations

import copy
import math
import random
import re
import uuid
from typing import Any

from app.engine.characters import CharacterSheet, CharacterType, InventoryItem, MutationEntry
from app.engine.data_store import GameData
from app.engine.dice import roll_dice
from app.engine.workshop import get_active_companion_robot
from app.engine.workshop_store import assign_robot_to_character
from app.engine.world_lore import WEATHER_CONDITIONS

_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")

_SENSORY_MUTATION_NAMES: frozenset[str] = frozenset(
    {
        "radar/sonar",
        "directional sense",
        "precognition",
        "infravision",
        "ultravision",
        "heightened vision",
        "heightened smell",
    }
)

_MIMICRY_MUTATION_NAMES: frozenset[str] = frozenset(
    {
        "shapechange",
        "sound imitation",
        "thought imitation",
        "empathy",
    }
)

_WATCH_LABELS: dict[int, str] = {
    1: "Dawn",
    2: "Morning",
    3: "Midday",
    4: "Afternoon",
    5: "Dusk",
    6: "Night",
}

_VALID_OP_MODES: tuple[str, ...] = ("programmed", "wild", "controlled")


def _resolve_rng(rng: random.Random | None) -> random.Random:
    return rng if rng is not None else random.Random()


def _norm_key(text: str) -> str:
    return _NON_ALNUM_RE.sub(" ", str(text or "").strip().lower()).strip()


def _hex_distance(q1: int, r1: int, q2: int, r2: int) -> int:
    return (abs(q1 - q2) + abs(q1 + r1 - q2 - r2) + abs(r1 - r2)) // 2


def _compass_direction(from_q: int, from_r: int, to_q: int, to_r: int) -> str:
    dx = math.sqrt(3) * ((to_q - from_q) + (to_r - from_r) / 2.0)
    dy = 1.5 * (to_r - from_r)
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return "here"
    angle = math.degrees(math.atan2(dy, dx))
    dirs = ("East", "Southeast", "South", "Southwest", "West", "Northwest", "North", "Northeast")
    idx = int(((angle + 360.0 + 22.5) % 360.0) // 45.0)
    return dirs[idx % 8]


def _append_journal(
    character: CharacterSheet,
    *,
    day: int,
    watch: int,
    hex_coord: str,
    terrain: str,
    event_type: str,
    title: str,
    flavor: str,
    mechanics: str,
) -> list[dict[str, Any]]:
    existing = copy.deepcopy(character.campaign_journal or [])
    entry = {
        "id": f"jrnl-{uuid.uuid4().hex[:8]}",
        "day": int(day),
        "watch": int(watch),
        "watch_label": _WATCH_LABELS.get(int(watch), "Morning"),
        "hex_coord": str(hex_coord),
        "terrain": str(terrain),
        "event_type": str(event_type),
        "title": str(title),
        "flavor": str(flavor),
        "mechanics": str(mechanics),
    }
    return [entry, *existing][:120]


def _find_inventory_item_index(
    character: CharacterSheet,
    artifact_id: str,
    name_fragments: tuple[str, ...],
) -> int | None:
    target_id = artifact_id.strip().lower()
    for idx, item in enumerate(character.inventory):
        if item.quantity <= 0:
            continue
        cat_id = str(item.catalog_id or "").strip().lower()
        rel_id = str(item.relic_artifact_id or "").strip().lower()
        if cat_id == target_id or rel_id == target_id:
            return idx
        norm_name = _norm_key(item.name)
        if any(frag in norm_name for frag in name_fragments):
            return idx
    return None


def _has_control_baton(character: CharacterSheet) -> bool:
    return (
        _find_inventory_item_index(character, "control-baton", ("control baton",)) is not None
    )


def _owned_mutation_names(character: CharacterSheet) -> set[str]:
    names: set[str] = set()
    for entry in (*character.physical_mutations, *character.mental_mutations):
        if isinstance(entry, MutationEntry):
            name = entry.name
        elif isinstance(entry, dict):
            name = str(entry.get("name") or "")
        else:
            name = str(entry or "")
        if name.strip():
            names.add(name.strip().lower())
    return names


def _find_hex(expedition: dict[str, Any], q: int, r: int) -> dict[str, Any] | None:
    for hx in expedition.get("hexes", []):
        if int(hx.get("q", 999)) == q and int(hx.get("r", 999)) == r:
            return hx
    return None


def _stack_item(
    inventory: list[InventoryItem],
    name: str,
    notes: str,
    quantity: int = 1,
    catalog_id: str = "",
) -> list[InventoryItem]:
    copied = [item.model_copy() for item in inventory]
    needle = name.strip().lower()
    for idx, entry in enumerate(copied):
        if entry.name.strip().lower() == needle:
            copied[idx] = entry.model_copy(update={"quantity": entry.quantity + quantity})
            return copied
    copied.append(
        InventoryItem(
            name=name[:160],
            quantity=quantity,
            notes=notes[:500],
            catalog_id=catalog_id[:120],
        )
    )
    return copied


def _consume_one_at(inventory: list[InventoryItem], idx: int) -> list[InventoryItem]:
    copied = [item.model_copy() for item in inventory]
    target = copied[idx]
    if target.quantity > 1:
        copied[idx] = target.model_copy(update={"quantity": target.quantity - 1})
    else:
        copied.pop(idx)
    return copied


def _reveal_radius_and_flag(
    expedition: dict[str, Any],
    center_q: int,
    center_r: int,
    radius: int,
) -> tuple[int, list[str]]:
    newly_revealed = 0
    flagged: list[str] = []
    for hx in expedition.get("hexes", []):
        dist = _hex_distance(center_q, center_r, int(hx["q"]), int(hx["r"]))
        if dist <= radius:
            if not hx.get("scouted"):
                hx["scouted"] = True
                newly_revealed += 1
            poi = str(hx.get("poi") or "")
            if poi in ("vault_objective", "rad_hotspot", "ruin_cache") and not hx.get("visited"):
                hx["rumored"] = True
                flagged.append(
                    f"{hx.get('poi_label') or poi.replace('_', ' ').title()} at ({hx['q']}, {hx['r']})"
                )
    return newly_revealed, flagged


def _reveal_one_poi(
    expedition: dict[str, Any],
    rng: random.Random,
    *,
    prefer_types: tuple[str, ...] = ("vault_objective", "ruin_cache", "alliance_outpost", "medical_bunker"),
) -> dict[str, Any] | None:
    hexes = expedition.get("hexes", [])
    candidates = [
        hx
        for hx in hexes
        if hx.get("poi")
        and hx.get("poi") != "settlement"
        and not hx.get("visited")
        and not hx.get("scouted")
    ]
    if not candidates:
        candidates = [
            hx
            for hx in hexes
            if hx.get("poi")
            and hx.get("poi") != "settlement"
            and not hx.get("visited")
            and not hx.get("rumored")
        ]
    if not candidates:
        return None
    for ptype in prefer_types:
        typed = [hx for hx in candidates if hx.get("poi") == ptype]
        if typed:
            picked = rng.choice(typed)
            picked["scouted"] = True
            picked["rumored"] = True
            return picked
    picked = rng.choice(candidates)
    picked["scouted"] = True
    picked["rumored"] = True
    return picked


def _has_depleted_powered_weapon(character: CharacterSheet) -> bool:
    for w in character.equipped_weapons:
        if (
            w.is_powered
            and w.max_shots is not None
            and w.max_shots > 0
            and w.shots_remaining is not None
            and w.shots_remaining < w.max_shots
        ):
            return True
    return False


def get_available_field_abilities(
    character: CharacterSheet,
    expedition: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Return every owned non-combat Field Artifact, Utility Mutation, and Plant Innate ability."""
    active_exp = (
        expedition
        if isinstance(expedition, dict)
        else (character.expedition_state if isinstance(character.expedition_state, dict) else None)
    )
    in_exp = active_exp is not None
    used_map: dict[str, Any] = (
        dict(active_exp.get("used_field_gear") or {}) if isinstance(active_exp, dict) else {}
    )
    steps_taken = int(active_exp.get("steps_taken", 0)) if in_exp and active_exp else 0
    day = int(active_exp.get("day", 1)) if in_exp and active_exp else 1
    watch = int(active_exp.get("watch", 1)) if in_exp and active_exp else 1
    weather_id = (
        str((active_exp.get("weather") or {}).get("id") or "clear_sky").strip().lower()
        if in_exp and active_exp
        else "clear_sky"
    )
    cur_hex = (
        _find_hex(active_exp, int(active_exp.get("current_q", 0)), int(active_exp.get("current_r", 0)))
        if in_exp and active_exp
        else None
    )
    cur_terrain = str((cur_hex or {}).get("terrain") or "clear").lower()
    cur_poi = str((cur_hex or {}).get("poi") or "").lower()
    at_haven = (not in_exp) or cur_poi == "settlement"
    on_power_hex = at_haven or cur_terrain == "ruins" or cur_poi in ("vault_objective", "ruin_cache")

    owned_muts = _owned_mutation_names(character)
    abilities: list[dict[str, Any]] = []

    # 1. Ultra-Violet & Infra-Red Goggles
    if _find_inventory_item_index(
        character, "uv-ir-goggles", ("ultra violet", "uv ir goggles", "uv goggles", "infra red goggles")
    ) is not None:
        last_step = used_map.get("uv-ir-goggles")
        avail = in_exp and (last_step is None or (steps_taken - int(last_step)) >= 2)
        reason = None
        if not in_exp:
            reason = "Start an expedition to run thermal/UV recon."
        elif last_step is not None and (steps_taken - int(last_step)) < 2:
            remaining = 2 - (steps_taken - int(last_step))
            reason = f"Recharging optics ({remaining} step(s) left)."
        abilities.append(
            {
                "id": "uv-ir-goggles",
                "kind": "artifact",
                "name": "Ultra-Violet & Infra-Red Goggles",
                "label": "Thermal/UV Recon Sweep",
                "summary": "Reveals all hexes within radius 2 and flags nearby Vaults/Hazards (1 per 2 steps).",
                "icon_slug": "uv-ir-goggles",
                "available": avail,
                "disabled_reason": reason,
                "consumes_item": False,
            }
        )

    # 2. Communication Sender
    if _find_inventory_item_index(
        character, "communication-sender", ("communication sender", "comm sender")
    ) is not None:
        already_used = bool(used_map.get("communication-sender"))
        avail = in_exp and not already_used
        reason = None if avail else (
            "Start an expedition to broadcast to Haven." if not in_exp else "Already used this expedition."
        )
        abilities.append(
            {
                "id": "communication-sender",
                "kind": "artifact",
                "name": "Communication Sender",
                "label": "100 km Frontier Broadcast",
                "summary": "Reveals 1 unrevealed POI/Vault hex via Haven relay and grants +2 next alliance Parley (1/expedition).",
                "icon_slug": "communication-sender",
                "available": avail,
                "disabled_reason": reason,
                "consumes_item": False,
            }
        )

    # 3. Energy Cell Charger
    if _find_inventory_item_index(
        character, "energy-cell-charger", ("energy cell charger",)
    ) is not None:
        already_used = bool(used_map.get("energy-cell-charger")) and not at_haven
        avail = on_power_hex and not already_used
        reason = None
        if not on_power_hex:
            reason = "Requires Haven Outpost, a Ruins hex, or a Vault hex."
        elif already_used:
            reason = "Already used in the field this expedition (unlimited at Haven)."
        abilities.append(
            {
                "id": "energy-cell-charger",
                "kind": "artifact",
                "name": "Energy Cell Charger",
                "label": "Broadcast Power Recharge",
                "summary": "Recharges 1 depleted powered weapon to full OR charges +1 Chemical Energy Cell (unlimited at Haven, 1/exp in Ruins/Vault).",
                "icon_slug": "energy-cell-charger",
                "available": avail,
                "disabled_reason": reason,
                "consumes_item": False,
            }
        )

    # 4. Sustenance Dose
    if _find_inventory_item_index(character, "sustenance-dose", ("sustenance dose",)) is not None:
        abilities.append(
            {
                "id": "sustenance-dose",
                "kind": "artifact",
                "name": "Sustenance Dose",
                "label": "Consume Sustenance Dose",
                "summary": "Consumes 1 dose to restore 2d6 HP immediately and add +2 Trail Rations.",
                "icon_slug": "sustenance-dose",
                "available": True,
                "disabled_reason": None,
                "consumes_item": True,
            }
        )

    # 5. Interra Shot & Suggestion Change
    for art_id, art_name, frags, label in (
        ("interra-shot", "Interra Shot", ("interra shot",), "Deploy Interra Shot"),
        ("suggestion-change", "Suggestion Change", ("suggestion change",), "Deploy Suggestion Change"),
    ):
        if _find_inventory_item_index(character, art_id, frags) is not None:
            abilities.append(
                {
                    "id": art_id,
                    "kind": "artifact",
                    "name": art_name,
                    "label": label,
                    "summary": "Consumes 1 dose: grants +3 Diplomacy on next encounter or resolves a non-robotic pending encounter peacefully.",
                    "icon_slug": art_id,
                    "available": True,
                    "disabled_reason": None,
                    "consumes_item": True,
                }
            )

    # 6. Control Baton
    if _has_control_baton(character):
        already_used = bool(used_map.get("control-baton"))
        avail = in_exp and not already_used
        reason = None if avail else (
            "Start an expedition to ping Ancient installations." if not in_exp else "Already pinged this expedition."
        )
        abilities.append(
            {
                "id": "control-baton",
                "kind": "artifact",
                "name": "Control Baton",
                "label": "Stage V Command Ping",
                "summary": "Reveals nearby Ruins/Vault POI and flags Stage V authority (+4 Robot Hijack bonus; 1/expedition).",
                "icon_slug": "control-baton",
                "available": avail,
                "disabled_reason": reason,
                "consumes_item": False,
            }
        )

    # 7. Weather Manipulation
    if "weather manipulation" in owned_muts:
        already_used = bool(used_map.get("weather-manipulation"))
        avail = in_exp and not already_used
        reason = None if avail else (
            "Start an expedition to manipulate sector weather." if not in_exp else "Already used this expedition."
        )
        abilities.append(
            {
                "id": "weather-manipulation",
                "kind": "mutation",
                "name": "Weather Manipulation",
                "label": "Clear Sector Skies",
                "summary": "Shifts active expedition weather immediately to Clear Fallout Sky (1/expedition).",
                "icon_slug": "weather-manipulation",
                "available": avail,
                "disabled_reason": reason,
                "consumes_item": False,
            }
        )

    # 8. Sensory Recon Pulse
    matched_sensory = next((m for m in sorted(owned_muts) if m in _SENSORY_MUTATION_NAMES), None)
    if matched_sensory is not None:
        already_used = bool(used_map.get("sensory-pulse"))
        avail = in_exp and not already_used
        reason = None if avail else (
            "Start an expedition to run sensory recon." if not in_exp else "Already used this expedition."
        )
        abilities.append(
            {
                "id": "sensory-pulse",
                "kind": "mutation",
                "name": matched_sensory.title(),
                "label": "Sensory Recon Sweep",
                "summary": "Reveals hexes within radius 2 and returns a compass bearing to the Sector Vault (1/expedition).",
                "icon_slug": "sensory-pulse",
                "available": avail,
                "disabled_reason": reason,
                "consumes_item": False,
            }
        )

    # 9. Mimicry / Camouflage Veil
    matched_mimic = next((m for m in sorted(owned_muts) if m in _MIMICRY_MUTATION_NAMES), None)
    if matched_mimic is not None:
        already_used = bool(used_map.get("mimicry-veil"))
        avail = in_exp and not already_used
        reason = None if avail else (
            "Start an expedition to activate camouflage veil." if not in_exp else "Already used this expedition."
        )
        abilities.append(
            {
                "id": "mimicry-veil",
                "kind": "mutation",
                "name": matched_mimic.title(),
                "label": "Mimicry & Camouflage Veil",
                "summary": "Grants automatic safe Evade or +3 Parley on the next encounter (1/expedition).",
                "icon_slug": "mimicry-veil",
                "available": avail,
                "disabled_reason": reason,
                "consumes_item": False,
            }
        )

    # 10. Photosynthesis (Photosynthetic Skin OR Sentient Plant innate!)
    if character.character_type == CharacterType.SENTIENT_PLANT or "photosynthetic skin" in owned_muts:
        last_day = used_map.get("photosynthesis")
        is_daylight = watch in (1, 2, 3, 4)
        is_storm = weather_id == "fallout_storm"
        avail = in_exp and is_daylight and not is_storm and (last_day != day)
        reason = None
        if not in_exp:
            reason = "Use during daylight watches on an expedition."
        elif not is_daylight:
            reason = "Requires daylight (Watches 1-4)."
        elif is_storm:
            reason = "Blocked by Fallout Storm canopy."
        elif last_day == day:
            reason = "Already photosynthesized today."
        abilities.append(
            {
                "id": "photosynthesis",
                "kind": "innate" if character.character_type == CharacterType.SENTIENT_PLANT else "mutation",
                "name": "Photosynthesis" if character.character_type == CharacterType.SENTIENT_PLANT else "Photosynthetic Skin",
                "label": "Solar Sap Recovery",
                "summary": "Heals 1d6 HP during daylight watches (Watches 1-4, non-storm; 1/day).",
                "icon_slug": "photosynthesis",
                "available": avail,
                "disabled_reason": reason,
                "consumes_item": False,
            }
        )

    # 11. Field Regeneration
    if "regeneration" in owned_muts:
        already_used = bool(used_map.get("field-regeneration"))
        avail = in_exp and not already_used
        reason = None if avail else (
            "Start an expedition to use Field Regeneration." if not in_exp else "Already used this expedition."
        )
        abilities.append(
            {
                "id": "field-regeneration",
                "kind": "mutation",
                "name": "Regeneration",
                "label": "Accelerated Field Regeneration",
                "summary": "Restores 2d6 HP instantly in the field (1/expedition).",
                "icon_slug": "field-regeneration",
                "available": avail,
                "disabled_reason": reason,
                "consumes_item": False,
            }
        )

    return abilities


def activate_field_ability(
    data: GameData,
    character: CharacterSheet,
    ability_id: str,
    *,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Validate and activate a non-combat Field Artifact, Utility Mutation, or Plant Innate power."""
    del data
    clean_id = str(ability_id or "").strip().lower()
    generator = _resolve_rng(rng)
    working_char = character.model_copy(deep=True)
    expedition = (
        copy.deepcopy(working_char.expedition_state)
        if isinstance(working_char.expedition_state, dict)
        else None
    )

    available_list = get_available_field_abilities(working_char, expedition)
    entry = next((item for item in available_list if item["id"] == clean_id), None)
    if entry is None:
        raise ValueError(f"Field ability '{clean_id}' is not available on this explorer.")
    if not entry["available"]:
        raise ValueError(
            entry["disabled_reason"] or f"Field ability '{clean_id}' cannot be activated right now."
        )

    used_map: dict[str, Any] = (
        dict(expedition.get("used_field_gear") or {}) if expedition is not None else {}
    )
    day = int(expedition.get("day", 1)) if expedition is not None else 1
    watch = int(expedition.get("watch", 1)) if expedition is not None else 1
    cur_q = int(expedition.get("current_q", 0)) if expedition is not None else 0
    cur_r = int(expedition.get("current_r", 0)) if expedition is not None else 0
    cur_hex = _find_hex(expedition, cur_q, cur_r) if expedition is not None else None
    terrain = str((cur_hex or {}).get("terrain") or "clear")
    hex_coord = f"({cur_q}, {cur_r})"
    explorer_name = working_char.name or "Explorer"

    title = entry["label"]
    flavor_line = ""
    mechanics_line = ""
    extra: dict[str, Any] = {}

    if clean_id == "uv-ir-goggles":
        assert expedition is not None
        revealed, flagged = _reveal_radius_and_flag(expedition, cur_q, cur_r, 2)
        used_map["uv-ir-goggles"] = int(expedition.get("steps_taken", 0))
        expedition["used_field_gear"] = used_map
        flavor_line = (
            f"{explorer_name} lowers the UV/IR Goggles and sweeps the horizon — heat signatures "
            "and isotope flares glow vividly across the surrounding hexes."
        )
        flag_note = f" Flagged: {', '.join(flagged)}." if flagged else ""
        mechanics_line = f"Thermal/UV Sweep revealed {revealed} new hex(es) within radius 2.{flag_note}"
        extra = {"revealed_count": revealed, "flagged_pois": flagged}

    elif clean_id == "communication-sender":
        assert expedition is not None
        picked = _reveal_one_poi(expedition, generator)
        used_map["communication-sender"] = True
        expedition["used_field_gear"] = used_map
        expedition["parley_bonus_next"] = max(2, int(expedition.get("parley_bonus_next") or 0))
        if picked is not None:
            lm = str(picked.get("landmark_name") or picked.get("poi_label") or "Sector POI")
            coord_str = f"({picked['q']}, {picked['r']})"
            poi_note = f"Haven relay pinpointed {lm} at {coord_str}."
            extra["revealed_hex"] = picked
        else:
            poi_note = "All major sector POIs are already charted."
        flavor_line = (
            f"{explorer_name} extends the Communication Sender's whip antenna and relays coordinates "
            "across 100 kilometers of crackling frontier ether."
        )
        mechanics_line = f"100 km Broadcast complete! {poi_note} +2 Parley bonus queued for next alliance encounter."
        extra["parley_bonus_next"] = expedition["parley_bonus_next"]

    elif clean_id == "energy-cell-charger":
        at_haven = expedition is None or str((cur_hex or {}).get("poi") or "") == "settlement"
        if expedition is not None and not at_haven:
            used_map["energy-cell-charger"] = True
            expedition["used_field_gear"] = used_map
        if _has_depleted_powered_weapon(working_char):
            recharged_name = ""
            updated_weapons = []
            for w in working_char.equipped_weapons:
                if (
                    not recharged_name
                    and w.is_powered
                    and w.max_shots is not None
                    and w.max_shots > 0
                    and w.shots_remaining is not None
                    and w.shots_remaining < w.max_shots
                ):
                    updated_weapons.append(w.model_copy(update={"shots_remaining": w.max_shots}))
                    recharged_name = w.name
                else:
                    updated_weapons.append(w)
            working_char = working_char.model_copy(update={"equipped_weapons": updated_weapons})
            flavor_line = (
                f"Inductive coils hum softly as the Energy Cell Charger tops off {recharged_name}'s "
                "power pack to full capacity."
            )
            mechanics_line = f"Recharged {recharged_name} to full shots/charges."
            extra = {"recharged_weapon": recharged_name}
        else:
            new_inv = _stack_item(
                working_char.inventory,
                "Chemical Energy Cell",
                notes="Single-use 1978 chemical energy cell charged from broadcast power.",
                quantity=1,
                catalog_id="chemical-energy-cell",
            )
            working_char = working_char.model_copy(update={"inventory": new_inv})
            flavor_line = (
                f"{explorer_name} snaps an empty casing into the Energy Cell Charger and draws "
                "fresh broadcast power straight from the old-world grid."
            )
            mechanics_line = "Charged +1 Chemical Energy Cell into pack."
            extra = {"cell_added": True}

    elif clean_id == "sustenance-dose":
        idx = _find_inventory_item_index(working_char, "sustenance-dose", ("sustenance dose",))
        assert idx is not None
        new_inv = _consume_one_at(working_char.inventory, idx)
        new_inv = _stack_item(
            new_inv,
            "Trail Rations",
            notes="Preserved nutrient buffer from Sustenance Dose.",
            quantity=2,
        )
        heal = roll_dice(2, 6, rng=generator)
        old_hp = int(working_char.current_hp)
        new_hp = min(int(working_char.max_hp), old_hp + heal)
        working_char = working_char.model_copy(
            update={"inventory": new_inv, "current_hp": new_hp}
        )
        flavor_line = (
            f"{explorer_name} pops a sealed Sustenance Dose. Warm synthetic nutrients surge "
            "through fatigued muscles."
        )
        mechanics_line = (
            f"Consumed 1x Sustenance Dose: restored +{new_hp - old_hp} HP "
            f"(2d6={heal}; {new_hp}/{working_char.max_hp} HP) and added +2 Trail Rations."
        )
        extra = {"healed_hp": new_hp - old_hp, "rations_added": 2}

    elif clean_id in ("interra-shot", "suggestion-change"):
        frags = ("interra shot",) if clean_id == "interra-shot" else ("suggestion change",)
        idx = _find_inventory_item_index(working_char, clean_id, frags)
        assert idx is not None
        new_inv = _consume_one_at(working_char.inventory, idx)
        working_char = working_char.model_copy(update={"inventory": new_inv})
        pending = (expedition or {}).get("pending_event") if expedition is not None else None
        is_non_robot_pending = (
            isinstance(pending, dict)
            and not bool(pending.get("resolved"))
            and str(pending.get("event_type") or "").lower() in ("encounter", "ambush", "alliance")
        )
        if expedition is not None and is_non_robot_pending and isinstance(pending, dict):
            target = str(pending.get("target_name") or pending.get("title") or "the encounter")
            pending_copy = copy.deepcopy(pending)
            pending_copy["resolved"] = True
            pending_copy["choices"] = []
            pending_copy["title"] = f"Calm Diplomacy: {target}"
            pending_copy["flavor_line"] = (
                f"{explorer_name} administers {entry['name']} — tension dissolves instantly as "
                f"{target} backs down without bloodshed."
            )
            pending_copy["mechanics_line"] = (
                f"Consumed 1x {entry['name']}: peacefully resolved {target} (+50 XP)."
            )
            expedition["pending_event"] = pending_copy
            working_char = working_char.model_copy(update={"xp": int(working_char.xp) + 50})
            flavor_line = pending_copy["flavor_line"]
            mechanics_line = pending_copy["mechanics_line"]
            extra = {"resolved_encounter": True, "xp_awarded": 50}
        else:
            if expedition is not None:
                expedition["diplomacy_boost"] = max(3, int(expedition.get("diplomacy_boost") or 0))
            flavor_line = (
                f"{explorer_name} readies a syringe of {entry['name']} for the next tense parley."
            )
            mechanics_line = f"Consumed 1x {entry['name']}: queued +3 Diplomacy boost on next Parley/Reaction check."
            extra = {"diplomacy_boost": 3}

    elif clean_id == "control-baton":
        assert expedition is not None
        used_map["control-baton"] = True
        expedition["used_field_gear"] = used_map
        expedition["control_baton_ping_active"] = True
        picked = _reveal_one_poi(
            expedition, generator, prefer_types=("vault_objective", "ruin_cache")
        )
        if picked is not None:
            lm = str(picked.get("landmark_name") or picked.get("poi_label") or "Ancient Site")
            poi_note = f" Pinged {lm} at ({picked['q']}, {picked['r']})."
            extra["revealed_hex"] = picked
        else:
            poi_note = " No unrevealed Ruins/Vault POIs remain."
        flavor_line = (
            "The Control Baton chimes with crisp Stage V harmonic authority, echoing off "
            "distant duralloy vaults and armored relics."
        )
        mechanics_line = f"Stage V Command Ping active (+4 Robot Hijack bonus).{poi_note}"
        extra["control_baton_ping_active"] = True

    elif clean_id == "weather-manipulation":
        assert expedition is not None
        old_weather = str((expedition.get("weather") or {}).get("label") or "storm skies")
        expedition["weather"] = copy.deepcopy(WEATHER_CONDITIONS[0])
        used_map["weather-manipulation"] = True
        expedition["used_field_gear"] = used_map
        flavor_line = (
            f"{explorer_name} reaches skyward and wrenches barometric currents apart — "
            f"{old_weather} shears away into calm amber sunshine."
        )
        mechanics_line = f"Weather cleared from {old_weather} to Clear Fallout Sky (clear_sky)."
        extra = {"previous_weather": old_weather, "new_weather_id": "clear_sky"}

    elif clean_id == "sensory-pulse":
        assert expedition is not None
        revealed, flagged = _reveal_radius_and_flag(expedition, cur_q, cur_r, 2)
        used_map["sensory-pulse"] = True
        expedition["used_field_gear"] = used_map
        vault = next(
            (hx for hx in expedition.get("hexes", []) if hx.get("poi") == "vault_objective"),
            None,
        )
        if vault is not None:
            dist = _hex_distance(cur_q, cur_r, int(vault["q"]), int(vault["r"]))
            bearing = _compass_direction(cur_q, cur_r, int(vault["q"]), int(vault["r"]))
            vault_note = f"Vault bearing: {bearing} ({dist} hex(es))."
            extra["vault_bearing"] = {"direction": bearing, "distance": dist}
        else:
            vault_note = "No sealed Vault detected in sector."
        flavor_line = (
            f"Focusing {entry['name']}, {explorer_name} traces echoes and faint isotope trails "
            "across the surrounding sector."
        )
        mechanics_line = f"Sensory Recon revealed {revealed} hex(es) within radius 2. {vault_note}"
        extra["revealed_count"] = revealed
        extra["flagged_pois"] = flagged

    elif clean_id == "mimicry-veil":
        assert expedition is not None
        used_map["mimicry-veil"] = True
        expedition["used_field_gear"] = used_map
        expedition["mimicry_veil_active"] = True
        flavor_line = (
            f"Using {entry['name']}, {explorer_name} blurs into wasteland shadows and echoes "
            "local callsigns with eerie perfection."
        )
        mechanics_line = "Mimicry Veil active: next encounter gains auto-Evade or +3 Parley."
        extra = {"mimicry_veil_active": True}

    elif clean_id == "photosynthesis":
        assert expedition is not None
        used_map["photosynthesis"] = day
        expedition["used_field_gear"] = used_map
        heal = roll_dice(1, 6, rng=generator)
        old_hp = int(working_char.current_hp)
        new_hp = min(int(working_char.max_hp), old_hp + heal)
        working_char = working_char.model_copy(update={"current_hp": new_hp})
        flavor_line = (
            f"{explorer_name} spreads living fronds beneath the amber sun, drinking clean radiant "
            "warmth straight into scarred bark and sap."
        )
        mechanics_line = (
            f"Solar Sap Recovery restored +{new_hp - old_hp} HP (1d6={heal}; "
            f"{new_hp}/{working_char.max_hp} HP)."
        )
        extra = {"healed_hp": new_hp - old_hp}

    elif clean_id == "field-regeneration":
        assert expedition is not None
        used_map["field-regeneration"] = True
        expedition["used_field_gear"] = used_map
        heal = roll_dice(2, 6, rng=generator)
        old_hp = int(working_char.current_hp)
        new_hp = min(int(working_char.max_hp), old_hp + heal)
        working_char = working_char.model_copy(update={"current_hp": new_hp})
        flavor_line = (
            f"Torn tissues knit rapidly together as {explorer_name}'s cellular regeneration "
            "flushes out trail exhaustion."
        )
        mechanics_line = (
            f"Accelerated Field Regeneration restored +{new_hp - old_hp} HP "
            f"(2d6={heal}; {new_hp}/{working_char.max_hp} HP)."
        )
        extra = {"healed_hp": new_hp - old_hp}

    if expedition is not None:
        working_char = working_char.model_copy(update={"expedition_state": expedition})

    updated_journal = _append_journal(
        working_char,
        day=day,
        watch=watch,
        hex_coord=hex_coord,
        terrain=terrain,
        event_type="field_gear",
        title=f"Field Gear: {title}",
        flavor=flavor_line,
        mechanics=mechanics_line,
    )
    working_char = working_char.model_copy(update={"campaign_journal": updated_journal})

    return (
        {
            "activated": True,
            "ability_id": clean_id,
            "title": title,
            "flavor_line": flavor_line,
            "mechanics_line": mechanics_line,
            "expedition": expedition,
            "field_abilities": get_available_field_abilities(working_char, expedition),
            **extra,
        },
        working_char,
    )


# ---------------------------------------------------------------------------
# Rogue Robot Hijacking & Companion Recruitment
# ---------------------------------------------------------------------------


def resolve_robot_operational_mode(
    creature: dict[str, Any],
    *,
    rng: random.Random | None = None,
) -> str:
    """Resolve a robotic unit's 1978 operational mode: programmed, wild, or controlled."""
    raw_mode = creature.get("operational_mode")
    if isinstance(raw_mode, dict):
        raw_mode = raw_mode.get("id") or raw_mode.get("name")
    if isinstance(raw_mode, str):
        cleaned = raw_mode.strip().lower()
        if cleaned in _VALID_OP_MODES:
            return cleaned

    source = creature.get("source_data") if isinstance(creature.get("source_data"), dict) else {}
    control_text = str(creature.get("control") or source.get("control") or "").lower()
    if "wild" in control_text:
        return "wild"
    if "self-controlled" in control_text:
        return "controlled"

    generator = _resolve_rng(rng)
    roll = generator.random()
    if roll < 0.55:
        return "programmed"
    if roll < 0.80:
        return "wild"
    return "controlled"


def attempt_robot_hijack(
    character: CharacterSheet,
    robot_creature: dict[str, Any],
    *,
    operational_mode: str = "programmed",
    security_stage: int | None = None,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Attempt to hijack or override a robotic unit using 1978 I.D. stages and Ancient tech."""
    generator = _resolve_rng(rng)
    working_char = character.model_copy(deep=True)
    op_mode = str(operational_mode or resolve_robot_operational_mode(robot_creature, rng=generator)).strip().lower()
    if op_mode not in _VALID_OP_MODES:
        op_mode = "programmed"

    raw_stage = security_stage if security_stage is not None else robot_creature.get("security_stage")
    stage = max(1, min(5, int(raw_stage if raw_stage is not None else 2)))
    robot_name = str(robot_creature.get("name") or "Robotic Unit").strip()

    has_baton = _has_control_baton(working_char)
    is_psh = working_char.character_type == CharacterType.PSH
    has_stage_auth = (int(working_char.stage_id or 0)) >= stage
    has_companion = get_active_companion_robot(working_char) is not None
    # In 1978 1E, in_artifact_mod is negative for smart explorers (IN 18 -> -3).
    # Negate it so higher IN gives a positive bonus on roll_total >= DC checks.
    in_bonus = -int(working_char.modifiers.in_artifact_mod)

    bonuses: dict[str, int] = {
        "control_baton": 4 if has_baton else 0,
        "psh_bonus": (3 if op_mode == "programmed" else 2) if is_psh else 0,
        "stage_id_bonus": 2 if has_stage_auth else 0,
        "companion_uplink": 1 if has_companion else 0,
        "in_artifact_mod": in_bonus,
    }
    auto_override = bool(has_baton and stage <= 4 and op_mode in ("programmed", "controlled"))
    dc = 7 + stage + (2 if op_mode == "wild" else 0)
    raw_roll = roll_dice(2, 6, rng=generator)
    roll_total = raw_roll + sum(bonuses.values())
    success = auto_override or (roll_total >= dc)
    feedback_damage = 0 if success else roll_dice(1, 6, rng=generator)

    if not success:
        new_hp = max(0, int(working_char.current_hp) - feedback_damage)
        working_char = working_char.model_copy(update={"current_hp": new_hp})

    can_recruit = bool(success and not has_companion)
    explorer_name = working_char.name or "Explorer"
    bonus_parts = [f"{k} {v:+d}" for k, v in bonuses.items() if v != 0]
    bonus_txt = ", ".join(bonus_parts) if bonus_parts else "no bonuses"

    if auto_override:
        flavor_line = (
            f"{explorer_name} raises the Control Baton — {robot_name}'s optic dome flashes emerald "
            f"and drops instantly to Stage {stage} command obedience!"
        )
        mechanics_line = (
            f"Control Baton Auto-Override succeeded vs Stage {stage} {op_mode} unit "
            f"(no roll needed; DC {dc})."
        )
    elif success:
        flavor_line = (
            f"Sparks snap across {robot_name}'s relay panel as {explorer_name} splices an override "
            "command straight into its logic core!"
        )
        mechanics_line = (
            f"Hijack SUCCESS vs Stage {stage} {op_mode} unit: "
            f"2d6={raw_roll} ({bonus_txt}) = {roll_total} >= DC {dc}."
        )
    else:
        flavor_line = (
            f"{robot_name}'s anti-tamper capacitors discharge a stinging arc into {explorer_name} "
            "as its security lock slams shut!"
        )
        mechanics_line = (
            f"Hijack FAILED vs Stage {stage} {op_mode} unit: "
            f"2d6={raw_roll} ({bonus_txt}) = {roll_total} < DC {dc}. "
            f"Feedback shock dealt {feedback_damage} HP ({working_char.current_hp}/{working_char.max_hp} HP)."
        )

    return (
        {
            "success": success,
            "auto_override": auto_override,
            "roll_raw": raw_roll,
            "roll_total": roll_total,
            "dc": dc,
            "bonuses": bonuses,
            "operational_mode": op_mode,
            "security_stage": stage,
            "can_recruit_companion": can_recruit,
            "feedback_damage": feedback_damage,
            "flavor_line": flavor_line,
            "mechanics_line": mechanics_line,
        },
        working_char,
    )


def recruit_hijacked_robot_as_companion(
    character: CharacterSheet,
    robot_creature: dict[str, Any],
) -> tuple[dict[str, Any], CharacterSheet]:
    """Bind a freshly hijacked robot into an empty Companion Robot slot."""
    if get_active_companion_robot(character) is not None:
        raise ValueError(
            "You already have a living Companion Robot assigned. Release or lose it before binding a hijacked unit."
        )

    source = robot_creature.get("source_data") if isinstance(robot_creature.get("source_data"), dict) else {}
    profile = robot_creature.get("combat_profile") if isinstance(robot_creature.get("combat_profile"), dict) else {}
    raw_name = str(robot_creature.get("name") or source.get("name") or "Hijacked Unit").strip()
    raw_slug = str(robot_creature.get("slug") or robot_creature.get("id") or "hijacked-unit").strip()
    raw_hp = (
        robot_creature.get("max_hp")
        or source.get("hit_points")
        or (robot_creature.get("stats") or {}).get("hit_points")
        or 40
    )
    try:
        parsed_hp = int(str(raw_hp).split()[0])
    except (TypeError, ValueError):
        parsed_hp = 40
    balanced_hp = max(20, min(90, parsed_hp))
    screen_hp = max(0, min(30, int(robot_creature.get("energy_screen_hp") or source.get("energy_screen_hp") or 0)))
    armor_class = max(1, min(10, int(profile.get("armor_class") or source.get("armor_class") or 3)))
    security_stage = max(1, min(5, int(robot_creature.get("security_stage") or 2)))

    tier = "security" if security_stage >= 4 else ("medical_recon" if security_stage == 3 else "utility")
    features = ["mental_poison_immune"]
    if tier == "security":
        features.extend(["frontline_guard", "sensor_targeting"])
    elif tier == "medical_recon":
        features.extend(["medical_patch", "sensor_targeting"])
    if screen_hp > 0:
        features.append("energy_screen")

    raw_attacks = profile.get("attacks") or []
    attacks = [
        {
            "name": str(atk.get("name") or "Manipulator Strike"),
            "damage_dice": str(atk.get("damage_dice") or "2d6"),
            "attack_type": str(atk.get("attack_type") or "melee"),
            "flavor_kind": str(atk.get("flavor_kind") or "energy"),
            "stun_turns": int(atk.get("stun_turns") or 0),
        }
        for atk in raw_attacks[:2]
        if isinstance(atk, dict)
    ] or [
        {
            "name": "Hijacked Manipulator",
            "damage_dice": "2d6",
            "attack_type": "melee",
            "flavor_kind": "blunt",
            "stun_turns": 0,
        }
    ]

    companion_payload = {
        "id": f"hijacked-{_NON_ALNUM_RE.sub('-', raw_slug.lower()).strip('-')[:48] or 'unit'}",
        "slug": f"hijacked-{_NON_ALNUM_RE.sub('-', raw_slug.lower()).strip('-')[:48] or 'unit'}",
        "name": f"{raw_name} (Override)",
        "tier": tier,
        "chassis_type": str(source.get("name") or raw_name),
        "classification": str(source.get("category") or "Hijacked Robotic Unit"),
        "armor_class": armor_class,
        "hit_dice": max(3, balanced_hp // 5),
        "current_hp": balanced_hp,
        "max_hp": balanced_hp,
        "hit_points": balanced_hp,
        "energy_screen_hp": screen_hp,
        "energy_screen_max_hp": screen_hp,
        "security_stage": security_stage,
        "weapons": [a["name"] for a in attacks],
        "attacks": attacks,
        "features": features,
        "status": "active",
        "kills": 0,
    }
    assigned, updated_char = assign_robot_to_character(character, companion_payload)
    exp = updated_char.expedition_state if isinstance(updated_char.expedition_state, dict) else {}
    day = int(exp.get("day", 1))
    watch = int(exp.get("watch", 1))
    hex_coord = f"({int(exp.get('current_q', 0))}, {int(exp.get('current_r', 0))})" if exp else "Arena"
    updated_journal = _append_journal(
        updated_char,
        day=day,
        watch=watch,
        hex_coord=hex_coord,
        terrain="ruins",
        event_type="robot_hijack",
        title=f"Companion Bound: {assigned['name']}",
        flavor=f"Override transponders lock cleanly — {assigned['name']} falls in behind {updated_char.name or 'Explorer'}!",
        mechanics=f"Recruited hijacked Stage {security_stage} unit ({balanced_hp} HP, AC {armor_class}).",
    )
    updated_char = updated_char.model_copy(update={"campaign_journal": updated_journal})
    return assigned, updated_char
