"""Character-scoped wasteland logistics, 1978 power cell/ammo reloading, and companion bonds.

Pure Python rules module (no FastAPI imports). All public functions are
non-mutating and return updated ``CharacterSheet`` copies.
"""

from __future__ import annotations

import copy
from typing import Any

from app.engine.characters import CharacterSheet
from app.engine.inventory_state import InventoryConflictError, is_explorer_at_haven
from app.engine.solo_campaign import (
    CampaignConflictError,
    get_active_campaign,
    get_haven_upgrade_ranks,
    has_active_campaign,
)
from app.engine.workshop import get_active_companion_robot, normalize_companion_robot

# ---------------------------------------------------------------------------
# 1. Trail Rations
# ---------------------------------------------------------------------------

_EXACT_RATION_NAMES: frozenset[str] = frozenset(
    {"rations", "iron rations", "food rations", "trail rations", "trail ration"}
)


def is_trail_ration_item(name: str) -> bool:
    """Return True if an inventory item name represents consumable Trail Rations."""
    low = str(name or "").strip().lower()
    if not low:
        return False
    return (
        "trail ration" in low
        or "dried ration" in low
        or low in _EXACT_RATION_NAMES
    )


def count_trail_rations(character: CharacterSheet) -> int:
    """Return total quantity of Trail Rations currently carried by ``character``."""
    total = 0
    for item in character.inventory:
        if item.quantity > 0 and is_trail_ration_item(item.name):
            total += int(item.quantity)
    return total


def consume_trail_ration(character: CharacterSheet) -> tuple[bool, CharacterSheet]:
    """Consume 1 unit of Trail Rations if owned, returning ``(consumed, updated_char)``."""
    working = character.model_copy(deep=True)
    new_inv = [item.model_copy() for item in working.inventory]
    for idx, item in enumerate(new_inv):
        if item.quantity > 0 and is_trail_ration_item(item.name):
            if item.quantity > 1:
                new_inv[idx] = item.model_copy(update={"quantity": item.quantity - 1})
            else:
                new_inv.pop(idx)
            updated = working.model_copy(
                update={
                    "inventory": new_inv,
                    "inventory_revision": int(working.inventory_revision) + 1,
                }
            )
            return True, updated
    return False, working


# ---------------------------------------------------------------------------
# 2. 1978 Energy Cells, Ammo Clips & Haven Solar Bench
# ---------------------------------------------------------------------------

ENERGY_CELL_RULES: dict[str, dict[str, Any]] = {
    "chemical energy cell": {
        "label": "Chemical Energy Cell",
        "reusable": False,
        "summary": "Single-use 1978 chemical power cell.",
    },
    "hydrogen energy cell": {
        "label": "Hydrogen Energy Cell",
        "reusable": False,
        "summary": "Single-use 1978 hydrogen power cell.",
    },
    "solar energy cell": {
        "label": "Solar Energy Cell",
        "reusable": True,
        "summary": "Reusable solar cell (canonical sunlight recharge; not consumed).",
    },
    "atomic energy cell": {
        "label": "Atomic Energy Cell",
        "reusable": True,
        "summary": "Reusable atomic cell (1000-year shelf life; not consumed).",
    },
}

_AMMO_CLIP_KEYWORDS: tuple[str, ...] = (
    "ammo clip",
    "slug clip",
    "slugs",
    "cartridges",
    "arrows",
    "bolts",
    "black powder",
)

_AMMO_WEAPON_EXCLUSIONS: tuple[str, ...] = (
    "crossbow",
    "bow (",
    "slug thrower",
    "pistol",
    "rifle",
    "shotgun",
    "gun",
    "carbine",
)


def is_energy_cell_item(name: str) -> tuple[bool, bool]:
    """Return ``(is_cell, is_reusable)`` for a 1978 Gamma World Energy Cell item name."""
    low = str(name or "").strip().lower()
    if not low or "charger" in low:
        return False, False
    for key, spec in ENERGY_CELL_RULES.items():
        if low == key or key in low:
            return True, bool(spec["reusable"])
    return False, False


def is_ammo_clip_item(name: str) -> bool:
    """Return True if ``name`` represents consumable projectile ammo rather than a weapon."""
    low = str(name or "").strip().lower()
    if not low:
        return False
    if any(excl in low for excl in _AMMO_WEAPON_EXCLUSIONS):
        return False
    return any(kw in low for kw in _AMMO_CLIP_KEYWORDS)


def compute_haven_reload_cost(
    character: CharacterSheet | None,
    is_powered: bool,
    target_kind: str = "weapon",
) -> int:
    """Compute Domar cost to recharge/reload gear at Haven's Solar Bench."""
    ranks = get_haven_upgrade_ranks(character)
    solar_rank = int(ranks.get("solar_bench", 0))
    robot_rank = int(ranks.get("robot_bay", 0))
    kind = str(target_kind or "weapon").strip().lower()

    if kind == "companion_screen":
        if robot_rank >= 2 or solar_rank >= 3:
            return 0
        return {0: 15, 1: 10, 2: 6}.get(solar_rank, 0)

    if is_powered:
        return {0: 20, 1: 12, 2: 6, 3: 0}.get(solar_rank, 0)
    return {0: 12, 1: 10, 2: 8, 3: 5}.get(solar_rank, 5)


def _consume_inventory_slot(inventory: list[Any], idx: int) -> list[Any]:
    new_inv = [item.model_copy() for item in inventory]
    entry = new_inv[idx]
    if entry.quantity > 1:
        new_inv[idx] = entry.model_copy(update={"quantity": entry.quantity - 1})
    else:
        new_inv.pop(idx)
    return new_inv


def _find_reload_source_slot(
    character: CharacterSheet,
    *,
    expect_cell: bool,
    cell_uid: str | None = None,
) -> tuple[int, bool]:
    """Locate an energy cell or ammo clip slot. Returns ``(index, is_reusable)``."""
    cleaned_uid = (cell_uid or "").strip()
    if cleaned_uid:
        for idx, item in enumerate(character.inventory):
            if item.item_uid == cleaned_uid and item.quantity > 0:
                if expect_cell:
                    is_cell, reusable = is_energy_cell_item(item.name)
                    if not is_cell:
                        raise ValueError(f"'{item.name}' is not a valid 1978 Energy Cell.")
                    return idx, reusable
                if not is_ammo_clip_item(item.name):
                    raise ValueError(f"'{item.name}' is not valid ammunition for this weapon.")
                return idx, False
        raise InventoryConflictError(
            "Selected cell/ammo slot is no longer available in inventory. Refresh and try again."
        )

    for idx, item in enumerate(character.inventory):
        if item.quantity <= 0:
            continue
        if expect_cell:
            is_cell, reusable = is_energy_cell_item(item.name)
            if is_cell:
                return idx, reusable
        elif is_ammo_clip_item(item.name):
            return idx, False

    if expect_cell:
        raise ValueError(
            "No 1978 Energy Cell carried. Buy a Chemical Energy Cell at Haven or recharge at the Solar Bench."
        )
    raise ValueError(
        "No matching ammo clip carried. Buy an Ammo Clip at Haven or reload at the Solar Bench."
    )


def reload_explorer_gear(
    character: CharacterSheet,
    *,
    target_kind: str = "weapon",
    weapon_uid: str | None = None,
    weapon_id: str | None = None,
    source: str = "cell",
    cell_uid: str | None = None,
    expected_revision: int | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Reload an equipped weapon or recharge a companion robot's Energy Screen."""
    if expected_revision is not None and int(character.inventory_revision) != int(expected_revision):
        raise InventoryConflictError(
            "Inventory changed since this view loaded (stale inventory revision). Refresh and try again."
        )

    t_kind = str(target_kind or "weapon").strip().lower()
    src = str(source or "cell").strip().lower()
    if t_kind not in ("weapon", "companion_screen"):
        raise ValueError(f"Unsupported reload target_kind {target_kind!r}.")
    if src not in ("cell", "ammo", "haven_bench"):
        raise ValueError(f"Unsupported reload source {source!r}.")

    working = character.model_copy(deep=True)
    consumed_item: str | None = None
    reusable_cell = False
    cost_domars = 0
    new_inv = [item.model_copy() for item in working.inventory]
    new_domars = int(working.domars)

    if t_kind == "weapon":
        w_uid = (weapon_uid or "").strip()
        w_id = (weapon_id or "").strip().lower()
        target_idx: int | None = None
        if w_uid:
            target_idx = next(
                (i for i, w in enumerate(working.equipped_weapons) if w.item_uid == w_uid),
                None,
            )
        if target_idx is None and w_id:
            target_idx = next(
                (i for i, w in enumerate(working.equipped_weapons) if w.id.lower() == w_id),
                None,
            )
        if target_idx is None:
            raise ValueError("Equipped weapon could not be found for reloading.")

        weapon = working.equipped_weapons[target_idx]
        if weapon.max_shots is None or int(weapon.max_shots) <= 0:
            raise ValueError(f"'{weapon.name}' does not require energy cells or ammunition.")
        if weapon.shots_remaining is None or int(weapon.shots_remaining) >= int(weapon.max_shots):
            raise ValueError("Weapon is already at full charge/ammo.")

        shots_before = int(weapon.shots_remaining)
        max_shots = int(weapon.max_shots)
        is_powered = bool(weapon.is_powered)

        if src == "cell":
            if not is_powered:
                raise ValueError(
                    f"'{weapon.name}' is an unpowered projectile weapon; use an Ammo Clip or Haven Bench."
                )
            slot_idx, reusable_cell = _find_reload_source_slot(
                working, expect_cell=True, cell_uid=cell_uid
            )
            slot_name = working.inventory[slot_idx].name
            if not reusable_cell:
                new_inv = _consume_inventory_slot(new_inv, slot_idx)
                consumed_item = slot_name
        elif src == "ammo":
            if is_powered:
                raise ValueError(
                    f"'{weapon.name}' is a powered weapon; use an Energy Cell or Haven Solar Bench."
                )
            slot_idx, _ = _find_reload_source_slot(working, expect_cell=False, cell_uid=cell_uid)
            consumed_item = working.inventory[slot_idx].name
            new_inv = _consume_inventory_slot(new_inv, slot_idx)
        else:
            if not is_explorer_at_haven(working):
                raise ValueError(
                    "Return to Haven Outpost (0, 0) to use the Solar Charger & Salvage Bench."
                )
            cost_domars = compute_haven_reload_cost(working, is_powered, "weapon")
            if new_domars < cost_domars:
                raise ValueError(
                    f"Need {cost_domars} Domars to reload '{weapon.name}' at Haven Bench (you have {new_domars})."
                )
            new_domars -= cost_domars

        new_weapons = list(working.equipped_weapons)
        new_weapons[target_idx] = weapon.model_copy(update={"shots_remaining": max_shots})
        updated = working.model_copy(
            update={
                "equipped_weapons": new_weapons,
                "inventory": new_inv,
                "domars": new_domars,
                "inventory_revision": int(working.inventory_revision) + 1,
            }
        )
        if src == "cell" and reusable_cell:
            summary = f"Recharged {weapon.name} ({shots_before}/{max_shots} -> {max_shots}/{max_shots}) using reusable Energy Cell (not consumed)."
        elif consumed_item:
            summary = f"Reloaded {weapon.name} ({shots_before}/{max_shots} -> {max_shots}/{max_shots}) consuming 1x {consumed_item}."
        elif cost_domars == 0:
            summary = f"Recharged {weapon.name} ({shots_before}/{max_shots} -> {max_shots}/{max_shots}) for free at Haven Solar Bench."
        else:
            summary = f"Reloaded {weapon.name} ({shots_before}/{max_shots} -> {max_shots}/{max_shots}) at Haven Bench for {cost_domars} Domars."

        return (
            {
                "reloaded": True,
                "target_kind": "weapon",
                "target_name": weapon.name,
                "weapon_uid": weapon.item_uid,
                "weapon_id": weapon.id,
                "source": src,
                "consumed_item": consumed_item,
                "reusable_cell": reusable_cell,
                "cost_domars": cost_domars,
                "shots_before": shots_before,
                "shots_after": max_shots,
                "max_shots": max_shots,
                "summary": summary,
            },
            updated,
        )

    # companion_screen
    if src == "ammo":
        raise ValueError(
            "Companion Energy Screens require an Energy Cell or Haven Solar Bench, not ammo clips."
        )
    active_comp = get_active_companion_robot(working)
    if active_comp is None:
        raise ValueError("Explorer has no active living companion robot to recharge.")
    scr_max = int(active_comp.get("energy_screen_max_hp") or 0)
    scr_cur = int(active_comp.get("energy_screen_hp") or 0)
    if scr_max <= 0:
        raise ValueError(f"{active_comp['name']} does not have an Energy Screen equipped.")
    if scr_cur >= scr_max:
        raise ValueError("Companion Energy Screen is already at full charge.")

    if src == "cell":
        slot_idx, reusable_cell = _find_reload_source_slot(
            working, expect_cell=True, cell_uid=cell_uid
        )
        slot_name = working.inventory[slot_idx].name
        if not reusable_cell:
            new_inv = _consume_inventory_slot(new_inv, slot_idx)
            consumed_item = slot_name
    else:
        if not is_explorer_at_haven(working):
            raise ValueError(
                "Return to Haven Outpost (0, 0) to recharge the Energy Screen at the Solar Bench."
            )
        cost_domars = compute_haven_reload_cost(working, True, "companion_screen")
        if new_domars < cost_domars:
            raise ValueError(
                f"Need {cost_domars} Domars to recharge {active_comp['name']}'s Energy Screen (you have {new_domars})."
            )
        new_domars -= cost_domars

    recharged = copy.deepcopy(active_comp)
    recharged["energy_screen_hp"] = scr_max
    recharged = normalize_companion_robot(recharged)
    target_slug = str(recharged.get("slug") or recharged.get("id") or "")
    new_companions = [
        recharged
        if isinstance(entry, dict)
        and str(entry.get("slug") or entry.get("id") or "") == target_slug
        else copy.deepcopy(entry)
        for entry in working.companions
    ]
    updated = working.model_copy(
        update={
            "companions": new_companions,
            "inventory": new_inv,
            "domars": new_domars,
            "inventory_revision": int(working.inventory_revision) + 1,
        }
    )
    comp_name = str(recharged.get("name") or "Companion Robot")
    if src == "cell" and reusable_cell:
        summary = f"Recharged {comp_name}'s Energy Screen ({scr_cur}/{scr_max} -> {scr_max}/{scr_max}) using reusable Energy Cell (not consumed)."
    elif consumed_item:
        summary = f"Recharged {comp_name}'s Energy Screen ({scr_cur}/{scr_max} -> {scr_max}/{scr_max}) consuming 1x {consumed_item}."
    elif cost_domars == 0:
        summary = f"Recharged {comp_name}'s Energy Screen ({scr_cur}/{scr_max} -> {scr_max}/{scr_max}) for free at Haven."
    else:
        summary = f"Recharged {comp_name}'s Energy Screen ({scr_cur}/{scr_max} -> {scr_max}/{scr_max}) at Haven Bench for {cost_domars} Domars."

    return (
        {
            "reloaded": True,
            "target_kind": "companion_screen",
            "target_name": f"{comp_name} Energy Screen",
            "source": src,
            "consumed_item": consumed_item,
            "reusable_cell": reusable_cell,
            "cost_domars": cost_domars,
            "shots_before": scr_cur,
            "shots_after": scr_max,
            "max_shots": scr_max,
            "summary": summary,
        },
        updated,
    )


# ---------------------------------------------------------------------------
# 3. Companion Robot Bond Progression (Character-Scoped, Permanent)
# ---------------------------------------------------------------------------

COMPANION_BOND_RANKS: tuple[dict[str, Any], ...] = (
    {
        "rank": 1,
        "min_xp": 0,
        "title": "Linked Unit",
        "perk": "Standard companion telemetry & escort link.",
    },
    {
        "rank": 2,
        "min_xp": 40,
        "title": "Field Partner",
        "perk": "+15% scavenge XP awareness & deeper field chatter.",
    },
    {
        "rank": 3,
        "min_xp": 100,
        "title": "Trusted Escort",
        "perk": "+1 Companion To-Hit bonus in combat.",
    },
    {
        "rank": 4,
        "min_xp": 180,
        "title": "Wasteland Veteran",
        "perk": "+1 Companion Damage & +15% salvage pouch Domars.",
    },
    {
        "rank": 5,
        "min_xp": 300,
        "title": "Iron Soulmate",
        "perk": "+2 Companion To-Hit, +2 Damage, & +10 Chassis Max HP.",
    },
)

MAX_COMPANION_MODULES = 3

COMPANION_MODULE_SPECS: tuple[dict[str, Any], ...] = (
    {
        "id": "sensor-mast",
        "name": "Long-Range Sensor Mast",
        "tier": 1,
        "required_bay_rank": 1,
        "cost_domars": 75,
        "summary": "+1 expedition starting recon radius & Long-Range Radar sensors.",
    },
    {
        "id": "duralloy-plates",
        "name": "Duralloy Armor Plates",
        "tier": 1,
        "required_bay_rank": 1,
        "cost_domars": 90,
        "summary": "Permanently adds +8 Max HP and improves Armor Class by 1 (min AC 1).",
    },
    {
        "id": "auto-triage",
        "name": "Auto-Triage Injector",
        "tier": 2,
        "required_bay_rank": 2,
        "cost_domars": 130,
        "summary": "Unlocks or upgrades Medical Patch to 2d6 healing.",
    },
    {
        "id": "salvage-winch",
        "name": "Salvage Magnet Winch",
        "tier": 2,
        "required_bay_rank": 2,
        "cost_domars": 120,
        "summary": "+20% Domars from wasteland salvage pouches.",
    },
    {
        "id": "targeting-bus",
        "name": "Overclocked Targeting Bus",
        "tier": 3,
        "required_bay_rank": 3,
        "cost_domars": 180,
        "summary": "Permanently grants +2 To-Hit and +2 Damage on companion attacks.",
    },
    {
        "id": "screen-capacitor",
        "name": "Auxiliary Screen Capacitor",
        "tier": 3,
        "required_bay_rank": 3,
        "cost_domars": 190,
        "summary": "Permanently adds +15 Energy Screen Max HP and enables Energy Screen.",
    },
)

_MODULE_SPEC_BY_ID: dict[str, dict[str, Any]] = {
    spec["id"]: spec for spec in COMPANION_MODULE_SPECS
}


def _bond_tier_for_xp(bond_xp: int) -> dict[str, Any]:
    xp = max(0, int(bond_xp))
    current = COMPANION_BOND_RANKS[0]
    for tier in COMPANION_BOND_RANKS:
        if xp >= int(tier["min_xp"]):
            current = tier
    return current


def compute_companion_bond_info(companion: dict[str, Any]) -> dict[str, Any]:
    """Compute permanent Bond Rank, combat/salvage bonuses, and installed modules."""
    bond_xp = max(0, int(companion.get("bond_xp") or 0))
    tier = _bond_tier_for_xp(bond_xp)
    bond_rank = int(tier["rank"])
    bond_title = str(tier["title"])

    next_tier = next(
        (t for t in COMPANION_BOND_RANKS if int(t["rank"]) == bond_rank + 1),
        None,
    )
    if next_tier is None:
        next_rank_xp: int | None = None
        progress_pct = 100
    else:
        floor_xp = int(tier["min_xp"])
        ceil_xp = int(next_tier["min_xp"])
        next_rank_xp = ceil_xp
        span = max(1, ceil_xp - floor_xp)
        progress_pct = max(0, min(100, round(((bond_xp - floor_xp) / span) * 100)))

    to_hit_bonus = 2 if bond_rank >= 5 else (1 if bond_rank >= 3 else 0)
    damage_bonus = 2 if bond_rank >= 5 else (1 if bond_rank >= 4 else 0)
    salvage_domars_mult = 1.15 if bond_rank >= 4 else 1.0
    bonus_max_hp = 10 if bond_rank >= 5 else 0

    perks = [
        str(t["perk"]) for t in COMPANION_BOND_RANKS if int(t["rank"]) <= bond_rank
    ]

    raw_mods = companion.get("installed_modules")
    installed_modules: list[str] = []
    if isinstance(raw_mods, list):
        for entry in raw_mods:
            clean = str(entry or "").strip().lower()
            if clean and clean not in installed_modules:
                installed_modules.append(clean)

    return {
        "bond_xp": bond_xp,
        "bond_rank": bond_rank,
        "bond_title": bond_title,
        "next_rank_xp": next_rank_xp,
        "progress_pct": progress_pct,
        "to_hit_bonus": to_hit_bonus,
        "damage_bonus": damage_bonus,
        "salvage_domars_mult": salvage_domars_mult,
        "bonus_max_hp": bonus_max_hp,
        "perks": perks,
        "expeditions_together": max(0, int(companion.get("expeditions_together") or 0)),
        "vault_rooms_together": max(0, int(companion.get("vault_rooms_together") or 0)),
        "installed_modules": installed_modules,
        "max_modules": MAX_COMPANION_MODULES,
    }


def award_companion_bond_xp(
    character: CharacterSheet,
    amount: int,
    *,
    reason: str = "",
    increment_expeditions: int = 0,
    increment_vault_rooms: int = 0,
) -> tuple[dict[str, Any] | None, CharacterSheet]:
    """Award permanent Bond XP to an explorer's active living companion robot."""
    active_comp = get_active_companion_robot(character)
    if active_comp is None:
        return None, character.model_copy(deep=True)

    working = character.model_copy(deep=True)
    comp = copy.deepcopy(active_comp)
    old_xp = max(0, int(comp.get("bond_xp") or 0))
    old_tier = _bond_tier_for_xp(old_xp)
    old_rank = int(old_tier["rank"])

    xp_gain = max(0, int(amount))
    new_xp = old_xp + xp_gain
    new_tier = _bond_tier_for_xp(new_xp)
    new_rank = int(new_tier["rank"])
    new_title = str(new_tier["title"])

    comp["bond_xp"] = new_xp
    comp["bond_rank"] = new_rank
    comp["bond_title"] = new_title
    comp["expeditions_together"] = max(
        0, int(comp.get("expeditions_together") or 0) + max(0, int(increment_expeditions))
    )
    comp["vault_rooms_together"] = max(
        0, int(comp.get("vault_rooms_together") or 0) + max(0, int(increment_vault_rooms))
    )

    if old_rank < 5 <= new_rank and not bool(comp.get("bond_rank5_hp_applied")):
        new_max_hp = int(comp["max_hp"]) + 10
        new_cur_hp = int(comp["current_hp"]) + 10
        comp["max_hp"] = new_max_hp
        comp["current_hp"] = new_cur_hp
        comp["hit_points"] = new_cur_hp
        comp["quarter_hp_threshold"] = max(1, new_max_hp // 4)
        comp["bond_rank5_hp_applied"] = True

    comp = normalize_companion_robot(comp)
    target_slug = str(comp.get("slug") or comp.get("id") or "")
    new_companions = [
        comp
        if isinstance(entry, dict)
        and str(entry.get("slug") or entry.get("id") or "") == target_slug
        else copy.deepcopy(entry)
        for entry in working.companions
    ]
    updated = working.model_copy(update={"companions": new_companions})

    update_info: dict[str, Any] = {
        "companion_name": str(comp.get("name") or "Companion Robot"),
        "xp_awarded": xp_gain,
        "old_xp": old_xp,
        "new_xp": new_xp,
        "old_rank": old_rank,
        "new_rank": new_rank,
        "rank_up": new_rank > old_rank,
        "bond_title": new_title,
        "reason": reason,
    }
    return update_info, updated


def install_companion_module(
    character: CharacterSheet,
    module_id: str,
    *,
    expected_revision: int | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Permanently install a Robot Servicing Bay chassis module onto the active companion."""
    clean_mid = str(module_id or "").strip().lower()
    spec = _MODULE_SPEC_BY_ID.get(clean_mid)
    if spec is None:
        valid_ids = ", ".join(s["id"] for s in COMPANION_MODULE_SPECS)
        raise ValueError(f"Unknown chassis module {module_id!r}. Valid IDs: {valid_ids}.")

    if not has_active_campaign(character):
        raise CampaignConflictError(
            "Start an active solo campaign to unlock Robot Servicing Bay module installations."
        )
    campaign = get_active_campaign(character)
    assert campaign is not None
    current_rev = int(campaign["campaign_revision"])
    if expected_revision is not None and int(expected_revision) != current_rev:
        raise CampaignConflictError(
            f"Campaign revision mismatch (expected {expected_revision}, current {current_rev}). Refresh and try again."
        )

    if not is_explorer_at_haven(character):
        raise ValueError(
            "Return to Haven Outpost (0, 0) to install companion chassis modules at Cog's Bay."
        )

    active_comp = get_active_companion_robot(character)
    if active_comp is None:
        raise ValueError("Explorer has no active living companion robot to upgrade.")

    ranks = get_haven_upgrade_ranks(character)
    robot_bay_rank = int(ranks.get("robot_bay", 0))
    req_rank = int(spec["required_bay_rank"])
    if robot_bay_rank < req_rank:
        raise ValueError(
            f"{spec['name']} requires Robot Servicing Bay Rank {req_rank} (currently Rank {robot_bay_rank})."
        )

    comp = copy.deepcopy(active_comp)
    installed = list(comp.get("installed_modules") or [])
    if clean_mid in installed:
        raise ValueError(f"{spec['name']} is already installed on {comp['name']}.")
    if len(installed) >= MAX_COMPANION_MODULES:
        raise ValueError(
            f"{comp['name']} already carries the maximum of {MAX_COMPANION_MODULES} chassis modules."
        )

    cost = int(spec["cost_domars"])
    if int(character.domars) < cost:
        raise ValueError(
            f"Need {cost} Domars to install {spec['name']} (you have {character.domars})."
        )

    features = list(comp.get("features") or [])
    sensors = list(comp.get("sensors") or [])

    if clean_mid == "sensor-mast":
        if "sensor_targeting" not in features:
            features.append("sensor_targeting")
        if "Long-Range Radar" not in sensors:
            sensors.append("Long-Range Radar")
    elif clean_mid == "duralloy-plates":
        new_max_hp = int(comp["max_hp"]) + 8
        new_cur_hp = int(comp["current_hp"]) + 8
        comp["max_hp"] = new_max_hp
        comp["current_hp"] = new_cur_hp
        comp["hit_points"] = new_cur_hp
        comp["quarter_hp_threshold"] = max(1, new_max_hp // 4)
        comp["armor_class"] = max(1, int(comp["armor_class"]) - 1)
    elif clean_mid == "auto-triage":
        if "medical_patch" not in features:
            features.append("medical_patch")
    elif clean_mid == "screen-capacitor":
        new_scr_max = int(comp.get("energy_screen_max_hp") or 0) + 15
        new_scr_cur = int(comp.get("energy_screen_hp") or 0) + 15
        comp["energy_screen_max_hp"] = new_scr_max
        comp["energy_screen_hp"] = new_scr_cur
        if "energy_screen" not in features:
            features.append("energy_screen")
    # salvage-winch and targeting-bus take effect dynamically from installed_modules.

    installed.append(clean_mid)
    comp["features"] = features
    comp["sensors"] = sensors
    comp["installed_modules"] = installed
    comp = normalize_companion_robot(comp)

    working = character.model_copy(deep=True)
    target_slug = str(comp.get("slug") or comp.get("id") or "")
    new_companions = [
        comp
        if isinstance(entry, dict)
        and str(entry.get("slug") or entry.get("id") or "") == target_slug
        else copy.deepcopy(entry)
        for entry in working.companions
    ]
    campaign["campaign_revision"] = current_rev + 1
    updated = working.model_copy(
        deep=True,
        update={
            "domars": int(working.domars) - cost,
            "companions": new_companions,
            "solo_campaign": campaign,
        },
    )
    summary = (
        f"Installed {spec['name']} (Tier {spec['tier']}) on {comp['name']} "
        f"for {cost} Domars ({len(installed)}/{MAX_COMPANION_MODULES} slots used)."
    )
    return (
        {
            "installed": True,
            "module_id": clean_mid,
            "module_name": str(spec["name"]),
            "tier": int(spec["tier"]),
            "cost_domars": cost,
            "installed_modules": list(comp["installed_modules"]),
            "max_modules": MAX_COMPANION_MODULES,
            "companion": comp,
            "summary": summary,
        },
        updated,
    )


# ---------------------------------------------------------------------------
# 4. Consolidated Logistics Status Payload
# ---------------------------------------------------------------------------

def build_logistics_status(character: CharacterSheet) -> dict[str, Any]:
    """Build the full character-scoped logistics and companion bond snapshot."""
    at_haven = is_explorer_at_haven(character)
    camp_active = has_active_campaign(character)
    campaign = get_active_campaign(character) if camp_active else None
    ranks = get_haven_upgrade_ranks(character)
    solar_rank = int(ranks.get("solar_bench", 0))
    robot_bay_rank = int(ranks.get("robot_bay", 0))
    domars = int(character.domars)

    energy_cells: list[dict[str, Any]] = []
    ammo_clips: list[dict[str, Any]] = []
    for idx, item in enumerate(character.inventory):
        if item.quantity <= 0:
            continue
        is_cell, reusable = is_energy_cell_item(item.name)
        if is_cell:
            energy_cells.append(
                {
                    "item_uid": item.item_uid,
                    "inventory_index": idx,
                    "name": item.name,
                    "quantity": int(item.quantity),
                    "reusable": reusable,
                    "summary": (
                        "Reusable cell (not consumed on recharge)."
                        if reusable
                        else "Single-use cell (consumed on recharge)."
                    ),
                }
            )
        elif is_ammo_clip_item(item.name):
            ammo_clips.append(
                {
                    "item_uid": item.item_uid,
                    "inventory_index": idx,
                    "name": item.name,
                    "quantity": int(item.quantity),
                    "notes": item.notes,
                }
            )

    has_cell = len(energy_cells) > 0
    has_ammo = len(ammo_clips) > 0

    reloadable_weapons: list[dict[str, Any]] = []
    for w in character.equipped_weapons:
        if w.max_shots is None or int(w.max_shots) <= 0:
            continue
        max_s = int(w.max_shots)
        cur_s = int(w.shots_remaining) if w.shots_remaining is not None else max_s
        needs_reload = cur_s < max_s
        is_pow = bool(w.is_powered)
        bench_cost = compute_haven_reload_cost(character, is_pow, "weapon")
        reloadable_weapons.append(
            {
                "item_uid": w.item_uid,
                "id": w.id,
                "weapon_uid": w.item_uid,
                "weapon_id": w.id,
                "name": w.name,
                "is_powered": is_pow,
                "is_ranged": bool(w.is_ranged),
                "shots_remaining": cur_s,
                "max_shots": max_s,
                "needs_reload": needs_reload,
                "haven_reload_cost": bench_cost,
                "haven_bench_cost_domars": bench_cost,
                "can_use_cell": bool(needs_reload and is_pow and has_cell),
                "can_use_ammo": bool(needs_reload and (not is_pow) and has_ammo),
                "can_use_haven_bench": bool(needs_reload and at_haven and domars >= bench_cost),
                "can_reload_cell": bool(needs_reload and is_pow and has_cell),
                "can_reload_ammo": bool(needs_reload and (not is_pow) and has_ammo),
                "can_reload_haven_bench": bool(needs_reload and at_haven and domars >= bench_cost),
            }
        )

    active_comp = get_active_companion_robot(character)
    companion_screen: dict[str, Any] | None = None
    companion_bond: dict[str, Any] | None = None
    if active_comp is not None:
        scr_max = int(active_comp.get("energy_screen_max_hp") or 0)
        scr_cur = int(active_comp.get("energy_screen_hp") or 0)
        if scr_max > 0:
            scr_needs = scr_cur < scr_max
            scr_cost = compute_haven_reload_cost(character, True, "companion_screen")
            companion_screen = {
                "available": True,
                "companion_name": str(active_comp.get("name") or "Companion Robot"),
                "current_hp": scr_cur,
                "max_hp": scr_max,
                "needs_recharge": scr_needs,
                "needs_reload": scr_needs,
                "haven_cost": scr_cost,
                "haven_bench_cost_domars": scr_cost,
                "can_use_cell": bool(scr_needs and has_cell),
                "can_use_haven_bench": bool(scr_needs and at_haven and domars >= scr_cost),
                "can_reload_cell": bool(scr_needs and has_cell),
                "can_reload_haven_bench": bool(scr_needs and at_haven and domars >= scr_cost),
            }

        bond_info = compute_companion_bond_info(active_comp)
        installed_set = set(bond_info["installed_modules"])
        slots_full = len(installed_set) >= MAX_COMPANION_MODULES
        module_catalog: list[dict[str, Any]] = []
        for spec in COMPANION_MODULE_SPECS:
            mid = str(spec["id"])
            is_inst = mid in installed_set
            req_rank = int(spec["required_bay_rank"])
            cost = int(spec["cost_domars"])
            lock_reason: str | None = None
            disabled_reason: str | None = None
            if is_inst:
                disabled_reason = "Already installed."
            elif slots_full:
                lock_reason = f"All {MAX_COMPANION_MODULES} chassis module slots filled."
                disabled_reason = lock_reason
            elif not camp_active:
                lock_reason = "Requires an active solo campaign."
                disabled_reason = lock_reason
            elif not at_haven:
                lock_reason = "Return to Haven Outpost (0, 0) to install."
                disabled_reason = lock_reason
            elif robot_bay_rank < req_rank:
                lock_reason = f"Requires Robot Servicing Bay Rank {req_rank}."
                disabled_reason = lock_reason
            elif domars < cost:
                disabled_reason = f"Requires {cost} Domars."

            module_catalog.append(
                {
                    **copy.deepcopy(spec),
                    "installed": is_inst,
                    "can_install": disabled_reason is None,
                    "lock_reason": lock_reason,
                    "disabled_reason": disabled_reason,
                }
            )

        companion_bond = {
            **bond_info,
            "name": str(active_comp.get("name") or "Companion Robot"),
            "slug": str(active_comp.get("slug") or active_comp.get("id") or ""),
            "companion_name": str(active_comp.get("name") or "Companion Robot"),
            "module_catalog": module_catalog,
        }

    return {
        "rations_count": count_trail_rations(character),
        "energy_cells": energy_cells,
        "ammo_clips": ammo_clips,
        "reloadable_weapons": reloadable_weapons,
        "companion_screen": companion_screen,
        "at_haven": at_haven,
        "has_active_campaign": camp_active,
        "solar_bench_rank": solar_rank,
        "robot_bay_rank": robot_bay_rank,
        "companion_bond": companion_bond,
        "inventory_revision": int(character.inventory_revision),
        "campaign_revision": int(campaign["campaign_revision"]) if campaign is not None else None,
    }
