"""Pure Python Portable Bundles & Offline Illustrated Chronicle Zine Builder.

No FastAPI imports. All public functions are non-mutating and run 100% offline
without API keys. Bundle imports strictly validate payloads, clamp currency
bounds, prevent path traversal, and allocate fresh IDs so existing explorers
are never silently overwritten.
"""

from __future__ import annotations

import base64
import copy
import time
import uuid
from typing import Any

from pydantic import ValidationError

from app.engine.campaign_presets import get_campaign_preset, get_earned_victor_titles
from app.engine.character_store import CharacterStore, validate_char_id
from app.engine.characters import CharacterSheet, CharacterType, default_campaign_stats
from app.engine.data_store import GameData
from app.engine.haven_siege import get_haven_siege_status
from app.engine.inventory_state import MAX_CURRENCY_VALUE
from app.engine.nemeses import (
    NEMESIS_SECTOR_NAMES,
    get_campaign_nemeses_view,
    get_grudge_label,
)
from app.engine.shared_haven import (
    MAX_LEDGER_ENTRIES,
    MAX_LOCKER_SLOTS,
    SharedHavenStore,
)
from app.engine.solo_campaign import (
    compute_haven_prosperity,
    get_active_campaign,
    get_campaign_summary,
    get_frontier_memory_view,
    get_haven_upgrade_ranks,
    has_active_campaign,
    resolve_alliance_emblem_url,
)
from app.engine.vehicles import get_active_vehicle, get_motor_pool_state
from app.engine.workshop import get_active_companion_robot
from app.engine.world_lore import (
    LORE_CODEX,
    WORLD_ATLAS_HERO_IMAGE,
    evaluate_alliance_standing,
    get_unlocked_lore_ids,
)

EXPLORER_BUNDLE_FORMAT = "gamma-world-1e-explorer-bundle"
COLONY_BUNDLE_FORMAT = "gamma-world-1e-colony-bundle"
BUNDLE_SCHEMA_VERSION = 1
MAX_JOURNAL_HIGHLIGHTS = 25

_HIGHLIGHT_EXACT_TYPES: frozenset[str] = frozenset(
    {
        "campaign_start",
        "campaign_milestone",
        "campaign_finale",
        "vault_objective",
        "siege",
        "haven_siege",
        "nemesis",
        "rescue",
        "mutation",
        "lore",
        "combat",
    }
)
_HIGHLIGHT_KEYWORDS: tuple[str, ...] = (
    "campaign",
    "vault",
    "siege",
    "nemesis",
    "rescue",
    "mutation",
    "lore",
    "combat",
    "finale",
)


def _validate_schema_version(bundle: dict[str, Any]) -> None:
    if "schema_version" not in bundle or bundle["schema_version"] is None:
        return
    version = bundle["schema_version"]
    if isinstance(version, bool) or version != BUNDLE_SCHEMA_VERSION:
        raise ValueError(
            f"Unsupported bundle schema_version {version!r} "
            f"(expected {BUNDLE_SCHEMA_VERSION})."
        )


def _safe_nonneg_int(value: Any, *, field_name: str, default: int = 0) -> int:
    if value is None:
        return default
    if isinstance(value, bool):
        raise ValueError(f"Invalid integer value for {field_name}.")
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid integer value for {field_name}.") from exc
    if parsed < 0:
        raise ValueError(f"{field_name} cannot be negative.")
    return parsed


def _append_colony_ledger(
    state: dict[str, Any],
    *,
    action: str,
    summary: str,
    timestamp: int,
) -> list[dict[str, Any]]:
    existing = [
        copy.deepcopy(entry)
        for entry in (state.get("recent_transfers") or [])
        if isinstance(entry, dict)
    ]
    entry = {
        "id": f"ldg-{uuid.uuid4().hex[:8]}",
        "action": action,
        "char_id": "colony",
        "char_name": "Colony Archive",
        "summary": summary,
        "timestamp": timestamp,
    }
    return [entry, *existing][:MAX_LEDGER_ENTRIES]


def _sanitize_locker_item(raw_item: Any, used_uids: set[str]) -> dict[str, Any] | None:
    if not isinstance(raw_item, dict):
        raise ValueError("Each shared locker item must be an object.")
    raw_qty = raw_item.get("quantity", 0)
    if isinstance(raw_qty, bool):
        raise ValueError("Locker item quantity must be an integer.")
    try:
        qty = int(raw_qty)
    except (TypeError, ValueError) as exc:
        raise ValueError("Locker item quantity must be an integer.") from exc
    if qty <= 0:
        return None
    name = str(raw_item.get("name") or "").strip()[:160]
    if not name:
        raise ValueError("Each shared locker item must include a name.")

    uid = f"lck-{uuid.uuid4().hex[:10]}"
    while uid in used_uids:
        uid = f"lck-{uuid.uuid4().hex[:10]}"
    used_uids.add(uid)

    shots_rem = raw_item.get("shots_remaining")
    max_shots = raw_item.get("max_shots")
    return {
        "locker_item_uid": uid,
        "name": name,
        "quantity": min(99999, qty),
        "notes": str(raw_item.get("notes") or "")[:500],
        "catalog_id": str(raw_item.get("catalog_id") or "")[:120],
        "shots_remaining": (
            _safe_nonneg_int(shots_rem, field_name="shots_remaining")
            if shots_rem is not None
            else None
        ),
        "max_shots": (
            _safe_nonneg_int(max_shots, field_name="max_shots")
            if max_shots is not None
            else None
        ),
        "item_condition": str(raw_item.get("item_condition") or "")[:80],
        "relic_artifact_id": str(raw_item.get("relic_artifact_id") or "")[:120],
        "relic_condition": str(raw_item.get("relic_condition") or "")[:80],
        "relic_chart": str(raw_item.get("relic_chart") or "")[:8],
        "relic_examined": bool(raw_item.get("relic_examined", False)),
        "deposited_by_id": str(raw_item.get("deposited_by_id") or "")[:96],
        "deposited_by_name": str(raw_item.get("deposited_by_name") or "Imported Archive")[:120],
        "deposited_at": (
            _safe_nonneg_int(raw_item.get("deposited_at"), field_name="deposited_at")
            if raw_item.get("deposited_at") is not None
            else int(time.time())
        ),
    }


def export_explorer_bundle(store: CharacterStore, char_id: str) -> dict[str, Any]:
    """Export an explorer sheet and optional portrait PNG into a portable bundle dict."""
    safe_id = validate_char_id(char_id)
    sheet = store.get_character(safe_id)
    if sheet is None:
        raise KeyError(f"Character '{safe_id}' not found")

    portraits_base = store.portraits_dir.resolve()
    portrait_path = (portraits_base / f"{safe_id}.png").resolve()
    portrait_data_uri: str | None = None
    try:
        portrait_path.relative_to(portraits_base)
    except ValueError as exc:
        raise ValueError("Portrait path escapes portraits directory.") from exc
    if portrait_path.is_file():
        raw = portrait_path.read_bytes()
        if raw:
            portrait_data_uri = (
                "data:image/png;base64," + base64.b64encode(raw).decode("ascii")
            )

    return {
        "format": EXPLORER_BUNDLE_FORMAT,
        "schema_version": BUNDLE_SCHEMA_VERSION,
        "exported_at": int(time.time()),
        "summary": {
            "source_id": safe_id,
            "name": sheet.name,
            "character_type": sheet.character_type.value,
            "xp": int(sheet.xp),
            "has_portrait": portrait_data_uri is not None,
            "has_active_campaign": has_active_campaign(sheet),
            "vehicle_count": len(get_motor_pool_state(sheet).get("vehicles") or []),
            "title_count": len(sheet.explorer_titles or []),
        },
        "character": sheet.model_dump(mode="json"),
        "portrait_data_uri": portrait_data_uri,
    }


def import_explorer_bundle(
    store: CharacterStore,
    bundle: dict[str, Any],
    *,
    new_name: str | None = None,
) -> CharacterSheet:
    """Strictly validate and import a portable explorer bundle under a fresh character ID."""
    if not isinstance(bundle, dict):
        raise ValueError("Explorer bundle must be a JSON object.")
    if bundle.get("format") != EXPLORER_BUNDLE_FORMAT:
        raise ValueError(
            f"Invalid explorer bundle format (expected '{EXPLORER_BUNDLE_FORMAT}')."
        )
    _validate_schema_version(bundle)

    raw_character = bundle.get("character")
    if not isinstance(raw_character, dict):
        raise ValueError("Explorer bundle is missing a valid 'character' object.")

    raw_portrait = bundle.get("portrait_data_uri")
    portrait_data_uri: str | None = None
    if raw_portrait is not None:
        if not isinstance(raw_portrait, str):
            raise ValueError("Explorer bundle 'portrait_data_uri' must be a string or null.")
        cleaned_portrait = raw_portrait.strip()
        portrait_data_uri = cleaned_portrait if cleaned_portrait else None

    try:
        sheet = CharacterSheet.model_validate(raw_character)
    except ValidationError as exc:
        details = "; ".join(
            f"{'.'.join(str(part) for part in err.get('loc', ())) or 'character'}: "
            f"{err.get('msg', 'invalid value')}"
            for err in exc.errors()
        )
        raise ValueError(f"Invalid explorer sheet in bundle: {details}") from exc

    updates: dict[str, Any] = {"id": None, "portrait_url": None}
    if new_name is not None and new_name.strip():
        updates["name"] = new_name.strip()[:120]
    prepared = sheet.model_copy(deep=True, update=updates)

    if portrait_data_uri:
        return store.save_character(prepared, portrait_base64=portrait_data_uri)
    return store.save_character(prepared)


def export_colony_bundle(shared_store: SharedHavenStore) -> dict[str, Any]:
    """Export the colony-wide Broken Spindle Shared Haven Locker state."""
    state = shared_store.load()
    return {
        "format": COLONY_BUNDLE_FORMAT,
        "schema_version": BUNDLE_SCHEMA_VERSION,
        "exported_at": int(time.time()),
        "shared_haven": state,
    }


def import_colony_bundle(
    shared_store: SharedHavenStore,
    bundle: dict[str, Any],
    *,
    merge_mode: str = "merge",
) -> dict[str, Any]:
    """Import a colony Shared Haven bundle using ``merge`` or ``replace`` semantics."""
    if not isinstance(bundle, dict):
        raise ValueError("Colony bundle must be a JSON object.")
    if bundle.get("format") != COLONY_BUNDLE_FORMAT:
        raise ValueError(
            f"Invalid colony bundle format (expected '{COLONY_BUNDLE_FORMAT}')."
        )
    _validate_schema_version(bundle)

    mode = str(merge_mode or "").strip().lower()
    if mode not in ("merge", "replace"):
        raise ValueError("merge_mode must be 'merge' or 'replace'.")

    raw_haven = bundle.get("shared_haven")
    if not isinstance(raw_haven, dict):
        raise ValueError("Colony bundle is missing a valid 'shared_haven' object.")

    incoming_domars = min(
        MAX_CURRENCY_VALUE,
        _safe_nonneg_int(raw_haven.get("domars", 0), field_name="shared_haven.domars"),
    )
    incoming_rev = _safe_nonneg_int(
        raw_haven.get("locker_revision", 0),
        field_name="shared_haven.locker_revision",
    )
    raw_items = raw_haven.get("items")
    if raw_items is None:
        raw_items = []
    if not isinstance(raw_items, list):
        raise ValueError("shared_haven.items must be a list.")

    current = shared_store.load()
    now = int(time.time())
    used_uids: set[str] = set()
    if mode == "merge":
        for existing in current["items"]:
            ex_uid = str(existing.get("locker_item_uid") or "").strip()
            if ex_uid:
                used_uids.add(ex_uid)

    sanitized_incoming: list[dict[str, Any]] = []
    for raw_item in raw_items:
        sanitized = _sanitize_locker_item(raw_item, used_uids)
        if sanitized is not None:
            sanitized_incoming.append(sanitized)

    preserved_beacons = copy.deepcopy(current["distress_beacons"])
    if mode == "merge":
        next_domars = min(MAX_CURRENCY_VALUE, int(current["domars"]) + incoming_domars)
        domars_added = next_domars - int(current["domars"])
        next_items = copy.deepcopy(current["items"])
        slots_left = max(0, MAX_LOCKER_SLOTS - len(next_items))
        added_items = sanitized_incoming[:slots_left]
        skipped_count = max(0, len(sanitized_incoming) - len(added_items))
        next_items.extend(added_items)
        next_rev = int(current["locker_revision"]) + 1
        summary = (
            f"Merged colony bundle: +{domars_added} Domars, +{len(added_items)} locker item(s)"
            + (f" ({skipped_count} skipped at slot cap)." if skipped_count else ".")
        )
        action = "import_bundle_merge"
    else:
        next_domars = incoming_domars
        next_items = sanitized_incoming[:MAX_LOCKER_SLOTS]
        skipped_count = max(0, len(sanitized_incoming) - len(next_items))
        next_rev = max(int(current["locker_revision"]), incoming_rev) + 1
        summary = (
            f"Replaced Shared Locker from colony bundle: {next_domars} Domars, "
            f"{len(next_items)} locker item(s)"
            + (f" ({skipped_count} truncated at slot cap)." if skipped_count else ".")
        )
        action = "import_bundle_replace"

    next_state = {
        "schema_version": 1,
        "locker_revision": next_rev,
        "domars": next_domars,
        "items": next_items,
        "distress_beacons": preserved_beacons,
        "recent_transfers": _append_colony_ledger(
            current,
            action=action,
            summary=summary,
            timestamp=now,
        ),
    }
    return shared_store.save(next_state)


def _format_vehicle_summary(rig: dict[str, Any]) -> dict[str, Any]:
    return {
        "vehicle_uid": str(rig.get("vehicle_uid") or ""),
        "name": str(rig.get("name") or ""),
        "icon_url": rig.get("icon_url"),
        "condition": str(rig.get("condition") or ""),
        "shield_hp": int(rig.get("shield_hp", 0) or 0),
        "max_shield_hp": int(rig.get("max_shield_hp", 0) or 0),
        "fuel": int(rig.get("fuel", 0) or 0),
        "max_fuel": int(rig.get("max_fuel", 0) or 0),
    }


def _select_journal_highlights(journal: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    indexed: list[tuple[int, int, dict[str, Any]]] = []
    for idx, entry in enumerate(journal or []):
        if not isinstance(entry, dict):
            continue
        ev_type = str(entry.get("event_type") or "").strip().lower()
        is_priority = ev_type in _HIGHLIGHT_EXACT_TYPES or any(
            kw in ev_type for kw in _HIGHLIGHT_KEYWORDS
        )
        indexed.append((0 if is_priority else 1, idx, copy.deepcopy(entry)))

    indexed.sort(key=lambda item: (item[0], item[1]))
    chosen = indexed[:MAX_JOURNAL_HIGHLIGHTS]
    chosen.sort(
        key=lambda item: (
            int(item[2].get("day") or 0),
            int(item[2].get("watch") or 0),
            -item[1],
        )
    )
    return [entry for _, _, entry in chosen]


def _build_offline_recap(
    explorer: dict[str, Any],
    campaign: dict[str, Any],
    stats: dict[str, int],
    factions: list[dict[str, Any]],
    sectors: list[dict[str, Any]],
    nemeses: list[dict[str, Any]],
    companion_robot: dict[str, Any] | None,
    motor_pool: dict[str, Any],
) -> str:
    name = str(explorer.get("name") or "Unnamed Wanderer")
    char_type = str(explorer.get("character_type") or "Humanoid")
    species = str(explorer.get("base_animal_species") or "").strip()
    origin = str(explorer.get("origin") or "").strip()

    if char_type == CharacterType.SENTIENT_PLANT.value and species:
        identity = f"{name}, an awakened {species} ({char_type})"
    elif species:
        identity = f"{name}, a {species} {char_type}"
    else:
        identity = f"{name}, a {char_type}"
    origin_clause = f" out of {origin}" if origin else ""

    all_muts = [
        str(m.get("name") or "")
        for m in [
            *(explorer.get("physical_mutations") or []),
            *(explorer.get("mental_mutations") or []),
        ]
        if isinstance(m, dict) and not m.get("is_defect") and m.get("name")
    ]
    mut_clause = (
        f" Marked by {', '.join(all_muts[:3])}, "
        if all_muts
        else " Carrying only grit and Old World cunning, "
    )

    if campaign["has_active_campaign"]:
        tier_suffix = (
            f" on the {campaign['ng_plus_label']} timeline"
            if campaign.get("ng_plus_tier") not in (None, "", "standard")
            else ""
        )
        code_part = f" ({campaign['preset_code']})" if campaign.get("preset_code") else ""
        seed_part = f" [seed {campaign['seed_code']}]" if campaign.get("seed_code") else ""
        para_1 = (
            f"In the scarred ruins of 2471 AD, {identity}{origin_clause} stepped into "
            f"\"{campaign['title']}\"{code_part}{tier_suffix}{seed_part}.{mut_clause}"
            f"{name} now stands at Day {campaign['campaign_day']} in {campaign['act_title']} "
            f"with {explorer['xp']:,} XP, {explorer['current_hp']}/{explorer['max_hp']} HP, "
            f"and Armor Class {explorer['armor_class']}."
        )
    else:
        para_1 = (
            f"Across the wild frontier of 2471 AD, {identity}{origin_clause} roams free of "
            f"any single faction chronicle.{mut_clause}{name} has hardened into a seasoned "
            f"survivor boasting {explorer['xp']:,} XP, {explorer['current_hp']}/{explorer['max_hp']} HP, "
            f"and Armor Class {explorer['armor_class']}."
        )

    cleared_names = [s["sector_name"] for s in sectors if s["vault_cleared"]][:3]
    sector_clause = (
        f" Key vaults fell across {', '.join(cleared_names)}."
        if cleared_names
        else " Uncharted vaults still pulse beneath the overgrowth ahead."
    )
    asset_bits: list[str] = []
    if companion_robot is not None:
        comp_name = str(companion_robot.get("name") or "an Ancient robot")
        comp_tier = str(companion_robot.get("tier") or "").strip()
        asset_bits.append(
            f"loyal unit {comp_name}" + (f" ({comp_tier})" if comp_tier else "")
        )
    active_veh = motor_pool.get("active_vehicle")
    fleet = motor_pool.get("vehicles") or []
    if isinstance(active_veh, dict) and active_veh.get("name"):
        asset_bits.append(f"the {active_veh['name']}")
    elif fleet:
        asset_bits.append(f"a Motor Pool of {len(fleet)} salvaged rig(s)")
    asset_clause = f" Riding alongside {' and '.join(asset_bits)}, " if asset_bits else " "

    para_2 = (
        f"The field ledger tallies {stats.get('expeditions_completed', 0)} expedition(s), "
        f"{stats.get('vaults_breached', 0)} vault(s) breached, "
        f"{stats.get('combats_won', 0)} skirmish(es) won, "
        f"{stats.get('relics_identified', 0)} relic(s) decoded, and "
        f"{stats.get('sieges_won', 0)} Haven siege defense(s), with "
        f"{stats.get('unlocked_lore_count', 0)}/{stats.get('total_lore_count', 0)} "
        f"data-slates recovered.{asset_clause}{sector_clause.lstrip()}"
    )

    faction_clause = ""
    if factions:
        top = factions[0]
        faction_clause = (
            f"Word among the Cryptic Alliances travels fast: {top['name']} regards {name} "
            f"as {top['standing']} ({top['reputation']:+d})."
        )
    nem_clause = ""
    if nemeses:
        defeated = [n["display_name"] for n in nemeses if n["status"] == "defeated"]
        active_nems = [n for n in nemeses if n["status"] != "defeated"]
        if defeated:
            nem_clause = f" The frontier whispers of the fall of {defeated[0]}."
        elif active_nems:
            top_nem = max(active_nems, key=lambda n: int(n.get("bounty_domars") or 0))
            nem_clause = (
                f" Yet {top_nem['display_name']} ({top_nem['grudge_label']}) still prowls "
                f"{top_nem['current_sector_name'] or 'the borderlands'}."
            )
    epilogue = campaign.get("epilogue")
    if isinstance(epilogue, dict) and epilogue.get("headline"):
        ep_line = (
            f"Chapter closed with \"{epilogue['headline']}\" — earning the title "
            f"{epilogue.get('victor_title') or 'Campaign Victor'}."
        )
        para_3 = " ".join(part.strip() for part in (ep_line, faction_clause, nem_clause) if part.strip())
    else:
        prosperity_label = str(
            (campaign.get("haven_prosperity") or {}).get("label") or "Frontier Camp"
        )
        closing = f"At Broken Spindle ({prosperity_label}), the next watch bell is already warming."
        para_3 = " ".join(part.strip() for part in (faction_clause, nem_clause, closing) if part.strip())

    return "\n\n".join((para_1, para_2, para_3))


def _build_markdown_export(payload: dict[str, Any]) -> str:
    exp = payload["explorer"]
    camp = payload["campaign"]
    stats = payload["stats"]
    attrs = exp["attributes"]
    lines: list[str] = [
        f"# {exp['name']} — Gamma World 1978 Chronicle Zine",
        "",
        f"**Type:** {exp['character_type']}"
        + (f" ({exp['base_animal_species']})" if exp.get("base_animal_species") else ""),
        f"**Campaign:** {camp['title']}"
        + (f" ({camp['preset_code']})" if camp.get("preset_code") else ""),
        f"**Act / Day:** {camp['act_title']} — Day {camp['campaign_day']}"
        if camp["has_active_campaign"]
        else f"**Status:** {camp['act_title']}",
        f"**Vitals:** HP {exp['current_hp']}/{exp['max_hp']} | AC {exp['armor_class']} | "
        f"XP {exp['xp']:,} | Domars {exp['domars']:,}",
        f"**Attributes:** MS {attrs['mental_strength']} | IN {attrs['intelligence']} | "
        f"DX {attrs['dexterity']} | CH {attrs['charisma']} | "
        f"CN {attrs['constitution']} | PS {attrs['physical_strength']}",
        "",
    ]
    if exp.get("explorer_titles"):
        lines.append(f"**Titles:** {', '.join(exp['explorer_titles'])}")
        lines.append("")
    if exp.get("physical_mutations"):
        phys = ", ".join(
            f"{m['name']}{' [Defect]' if m.get('is_defect') else ''}"
            for m in exp["physical_mutations"]
        )
        lines.append(f"**Physical Mutations:** {phys}")
    if exp.get("mental_mutations"):
        ment = ", ".join(
            f"{m['name']}{' [Defect]' if m.get('is_defect') else ''}"
            for m in exp["mental_mutations"]
        )
        lines.append(f"**Mental Mutations:** {ment}")
    if exp.get("physical_mutations") or exp.get("mental_mutations"):
        lines.append("")

    lines.extend(
        [
            "## Adventure Recap",
            "",
            payload["offline_recap"],
            "",
            "## Expedition & Campaign Stats",
            "",
            "| Metric | Value |",
            "| --- | ---: |",
            f"| Expeditions Completed | {stats.get('expeditions_completed', 0)} |",
            f"| Vaults Breached | {stats.get('vaults_breached', 0)} |",
            f"| Combats Won | {stats.get('combats_won', 0)} |",
            f"| Relics Identified | {stats.get('relics_identified', 0)} |",
            f"| Domars Earned | {stats.get('domars_earned', 0):,} |",
            f"| Sieges Won | {stats.get('sieges_won', 0)} |",
            f"| Cleared Sectors | {stats.get('completed_sectors_count', 0)} |",
            f"| Lore Slates Unlocked | {stats.get('unlocked_lore_count', 0)}/{stats.get('total_lore_count', 0)} |",
            "",
        ]
    )

    if payload["factions"]:
        lines.extend(["## Cryptic Alliance Standings", ""])
        for fac in payload["factions"]:
            lines.append(
                f"- **{fac['name']}**: {fac['standing']} ({fac['reputation']:+d})"
            )
        lines.append("")

    if payload["sectors"]:
        lines.extend(["## Frontier Memory & Sectors", ""])
        for sec in payload["sectors"]:
            badge = "Vault Cleared" if sec["vault_cleared"] else "Visited"
            boon_txt = f" — Boon: {sec['boon_name']}" if sec["boon_name"] else ""
            lines.append(f"- **{sec['sector_name']}** ({badge}){boon_txt}")
        lines.append("")

    if payload["nemeses"]:
        lines.extend(["## Wasteland Nemeses", ""])
        for nem in payload["nemeses"]:
            scars = f" | Scars: {', '.join(nem['scars'])}" if nem["scars"] else ""
            lines.append(
                f"- **{nem['display_name']}** — {nem['status'].title()} "
                f"({nem['grudge_label']}, Bounty {nem['bounty_domars']} Domars){scars}"
            )
        lines.append("")

    comp = payload["companion_robot"]
    motor = payload["motor_pool"]
    if comp is not None or motor["vehicles"]:
        lines.extend(["## Companion Robot & Motor Pool", ""])
        if comp is not None:
            lines.append(
                f"- **Companion:** {comp.get('name', 'Robot')} "
                f"({comp.get('tier', 'Unit')}) — HP {comp.get('current_hp', 0)}/{comp.get('max_hp', 0)}"
            )
        for veh in motor["vehicles"]:
            lines.append(
                f"- **Vehicle:** {veh['name']} ({veh['condition']}) — "
                f"Fuel {veh['fuel']}/{veh['max_fuel']}, Shield {veh['shield_hp']}/{veh['max_shield_hp']}"
            )
        lines.append("")

    epilogue = camp.get("epilogue")
    if isinstance(epilogue, dict) and epilogue.get("headline"):
        lines.extend(
            [
                f"## Epilogue: {epilogue['headline']}",
                "",
                str(epilogue.get("narrative") or ""),
                "",
            ]
        )

    if payload["journal_highlights"]:
        lines.extend(["## Journal Highlights", ""])
        for entry in payload["journal_highlights"]:
            day = entry.get("day", "?")
            watch = entry.get("watch_label") or f"W{entry.get('watch', '?')}"
            title = entry.get("title") or entry.get("event_type") or "Entry"
            detail = entry.get("flavor") or entry.get("mechanics") or ""
            lines.append(f"- **Day {day} ({watch}) — {title}:** {detail}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def build_chronicle_zine_payload(
    data: GameData,
    character: CharacterSheet,
) -> dict[str, Any]:
    """Assemble the complete Illustrated Campaign Chronicle Zine payload 100% offline."""
    explorer = {
        "id": character.id or "",
        "name": character.name or "Unnamed Wanderer",
        "character_type": character.character_type.value,
        "base_animal_species": character.base_animal_species,
        "origin": character.origin or "",
        "portrait_url": character.portrait_url,
        "max_hp": int(character.max_hp),
        "current_hp": int(character.current_hp),
        "armor_class": int(character.armor_class),
        "xp": int(character.xp),
        "domars": int(character.domars),
        "gold": int(character.gold),
        "stage_id": character.stage_id,
        "attributes": character.attributes.model_dump(mode="json"),
        "modifiers": character.modifiers.model_dump(mode="json"),
        "physical_mutations": [m.model_dump(mode="json") for m in character.physical_mutations],
        "mental_mutations": [m.model_dump(mode="json") for m in character.mental_mutations],
        "explorer_titles": list(character.explorer_titles or []),
        "victor_titles": get_earned_victor_titles(character),
        "backstory": character.backstory or "",
        "notes": character.notes or "",
    }

    campaign_active = has_active_campaign(character)
    if campaign_active:
        raw_campaign = get_active_campaign(character)
        assert raw_campaign is not None
        summary = get_campaign_summary(character)
        assert summary is not None
        preset = get_campaign_preset(raw_campaign["preset_id"])
        spine = raw_campaign["spine"]
        campaign = {
            "has_active_campaign": True,
            "preset_id": str(raw_campaign["preset_id"]),
            "preset_code": str(preset.get("code") or ""),
            "title": str(raw_campaign["title"]),
            "cover_image": str(preset.get("cover_image") or WORLD_ATLAS_HERO_IMAGE),
            "ng_plus_tier": str(summary["ng_plus_tier"]),
            "ng_plus_label": str(summary["ng_plus_label"]),
            "seed_code": str(summary["seed_code"]),
            "rules_modifiers": copy.deepcopy(summary["rules_modifiers"]),
            "is_endless": bool(summary["is_endless"]),
            "endless_tier": int(summary["endless_tier"]),
            "act": int(spine["act"]),
            "act_title": str(spine["act_title"]),
            "campaign_day": int(raw_campaign["campaign_day"]),
            "haven_prosperity": copy.deepcopy(raw_campaign["haven_prosperity"]),
            "facility_ranks": get_haven_upgrade_ranks(character),
            "epilogue": copy.deepcopy(spine.get("epilogue")),
        }
    else:
        campaign = {
            "has_active_campaign": False,
            "preset_id": None,
            "preset_code": "",
            "title": "Independent Wasteland Career",
            "cover_image": WORLD_ATLAS_HERO_IMAGE,
            "ng_plus_tier": "standard",
            "ng_plus_label": "Standard Timeline",
            "seed_code": "",
            "rules_modifiers": {},
            "is_endless": False,
            "endless_tier": 0,
            "act": 0,
            "act_title": "Free Roam — 2471 AD",
            "campaign_day": 0,
            "haven_prosperity": compute_haven_prosperity({}),
            "facility_ranks": get_haven_upgrade_ranks(None),
            "epilogue": None,
        }

    stats = default_campaign_stats()
    if isinstance(character.campaign_stats, dict):
        for key, value in character.campaign_stats.items():
            if isinstance(value, bool):
                continue
            try:
                stats[str(key)] = int(value)
            except (TypeError, ValueError):
                continue
    siege_status = get_haven_siege_status(character)
    stats["sieges_won"] = max(
        int(stats.get("sieges_won", 0)),
        int(siege_status.get("sieges_won") or 0),
    )
    stats["completed_sectors_count"] = len(character.completed_sectors or [])
    stats["unlocked_lore_count"] = len(get_unlocked_lore_ids(character))
    stats["total_lore_count"] = len(LORE_CODEX)

    raw_alliances = (
        (data.alliances or {}).get("alliances", [])
        if isinstance(data.alliances, dict)
        else []
    )
    factions: list[dict[str, Any]] = []
    for alliance in raw_alliances:
        if not isinstance(alliance, dict) or not alliance.get("id"):
            continue
        standing = evaluate_alliance_standing(alliance, character)
        rep = int(standing.get("reputation") or 0)
        if rep == 0:
            continue
        aid = str(alliance["id"])
        factions.append(
            {
                "id": aid,
                "name": str(alliance.get("name") or aid),
                "reputation": rep,
                "standing": str(standing.get("standing") or "Neutral"),
                "emblem_url": standing.get("emblem_url") or resolve_alliance_emblem_url(aid),
            }
        )
    factions.sort(key=lambda fac: (-abs(fac["reputation"]), fac["name"].lower()))

    memory_view = get_frontier_memory_view(character)
    sectors: list[dict[str, Any]] = []
    for sid, entry in (memory_view.get("sectors") or {}).items():
        if not isinstance(entry, dict):
            continue
        boon = entry.get("sector_boon") if isinstance(entry.get("sector_boon"), dict) else {}
        sectors.append(
            {
                "sector_id": str(sid),
                "sector_name": str(entry.get("sector_name") or sid),
                "vault_cleared": bool(entry.get("vault_cleared", False)),
                "boon_name": str(boon.get("name") or ""),
                "boon_summary": str(boon.get("summary") or ""),
                "remembered_landmarks": [
                    str(lm)
                    for lm in (entry.get("remembered_landmarks") or [])
                    if str(lm).strip()
                ],
            }
        )
    sectors.sort(key=lambda s: (not s["vault_cleared"], s["sector_name"].lower()))

    nemeses: list[dict[str, Any]] = []
    for nem in get_campaign_nemeses_view(character):
        sec_id = str(nem.get("current_sector_id") or "")
        nemeses.append(
            {
                "display_name": str(nem.get("display_name") or ""),
                "status": str(nem.get("status") or "roaming"),
                "grudge_label": str(
                    nem.get("grudge_label")
                    or get_grudge_label(int(nem.get("grudge_level") or 0))
                ),
                "scars": [str(s) for s in (nem.get("scars") or []) if str(s).strip()],
                "bounty_domars": int(nem.get("bounty_domars") or 0),
                "current_sector_name": str(
                    nem.get("current_sector_name")
                    or NEMESIS_SECTOR_NAMES.get(sec_id, "")
                ),
                "portrait_url": nem.get("portrait_url"),
                "emblem_url": nem.get("emblem_url"),
            }
        )

    companion_robot = get_active_companion_robot(character)
    pool = get_motor_pool_state(character)
    active_rig = get_active_vehicle(character)
    motor_pool = {
        "active_vehicle": _format_vehicle_summary(active_rig) if active_rig is not None else None,
        "active_vehicle_id": pool.get("active_vehicle_id"),
        "vehicles": [_format_vehicle_summary(v) for v in (pool.get("vehicles") or [])],
    }

    journal_highlights = _select_journal_highlights(character.campaign_journal)
    offline_recap = _build_offline_recap(
        explorer,
        campaign,
        stats,
        factions,
        sectors,
        nemeses,
        companion_robot,
        motor_pool,
    )

    payload: dict[str, Any] = {
        "explorer": explorer,
        "campaign": campaign,
        "stats": stats,
        "factions": factions,
        "sectors": sectors,
        "nemeses": nemeses,
        "companion_robot": companion_robot,
        "motor_pool": motor_pool,
        "journal_highlights": journal_highlights,
        "offline_recap": offline_recap,
    }
    payload["markdown_export"] = _build_markdown_export(payload)
    return payload
