"""Gamma World v2 Antigravity MCP App Server (SEP-1865 + com.google.antigravity/ui)."""

from __future__ import annotations

import base64
import io
import os
import random
import re
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from PIL import Image

from app import __version__
from app.engine.artifacts import (
    build_mystery_artifact_prompt,
    get_charts_metadata,
    list_artifact_categories,
    list_artifacts,
    list_common_items,
    roll_artifact_condition,
    roll_salvage,
    step_examination,
)
from app.engine.character_store import CharacterStore, CharacterUpdateRequest, validate_char_id
from app.engine.characters import (
    AttributeRollMethod,
    CharacterSheet,
    CharacterType,
    EquippedWeapon,
    FinalizeCharacterRequest,
    GenerateCharacterRequest,
    InventoryItem,
    MutationSelectionMethod,
    finalize_character as engine_finalize_character,
    generate_character as engine_generate_character,
    has_total_carapace,
)
from app.engine.combat import (
    resolve_combat_aftermath,
    resolve_companion_robot_turn,
    resolve_incapacitated_turn,
    resolve_inventory_item_use,
    resolve_monster_turn,
    resolve_player_mental_attack,
    resolve_player_physical_power,
    resolve_player_rest_turn,
    resolve_player_weapon_attack,
    start_combat as engine_start_combat,
)
from app.engine.combat_catalog import (
    compute_character_combat_modifiers,
    get_artifact_combat_rule,
)
from app.engine.creatures import (
    get_creature as engine_get_creature,
    list_creatures as engine_list_creatures,
    roll_creature_encounter,
)
from app.engine.data_store import load_game_data
from app.engine.encounters import (
    list_alliances,
    list_terrains,
    roll_reaction,
    roll_terrain_encounter,
)
from app.engine.equipment import (
    equip_item_on_character,
    get_outfitter_catalog,
    heal_character,
)
from app.engine.expedition import (
    camp_and_rest,
    end_expedition,
    record_expedition_combat_return,
    resolve_expedition_choice,
    scavenge_current_hex,
    start_expedition,
    travel_to_hex,
)
from app.engine.expedition_flavor import (
    narrate_advanced_medical,
    narrate_antidote_treatment,
    narrate_mutation_manifest,
    narrate_poison_event,
    narrate_radiation_event,
)
from app.engine.experience import (
    award_experience,
    get_experience_status,
    roll_experience_bonus,
)
from app.engine.matrices import (
    resolve_mental_attack,
    resolve_physical_attack_m1,
    resolve_physical_attack_m2,
    resolve_poison,
    resolve_radiation,
)
from app.engine.survival import (
    apply_advanced_medical_device,
    apply_antidote_treatment,
    apply_poison_exposure,
    apply_radiation_exposure,
)
from app.engine.workshop import (
    build_custom_robot as engine_build_custom_robot,
    generate_mutant_creature as engine_generate_mutant_creature,
    list_plant_mutations,
    list_robot_archetypes,
)
from app.engine.workshop_store import WorkshopStore, sync_companion_combat_state
from app.server.ai_bridge import build_backstory_prompt, build_portrait_prompt
from app.server.config import Settings, load_settings

APP_URI = "ui://gamma-world/app.html"

PANE_META: dict[str, Any] = {
    "ui": {"resourceUri": APP_URI},
    "com.google.antigravity/ui": {
        "entrypoints": [
            {"type": "aux_pane", "title": "Gamma World"},
            {"type": "global", "title": "Gamma World"},
        ]
    },
}

APP_AND_MODEL_META: dict[str, Any] = {
    "ui": {"visibility": ["model", "app"]},
}

APP_ONLY_META: dict[str, Any] = {
    "ui": {"visibility": ["app"]},
}

_SAFE_THUMB_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,119}$")
_THUMB_KIND_FOLDERS: dict[str, str] = {
    "creature": "creatures",
    "character": "characters",
    "item": "items",
}


def _render_mcp_app_html() -> str:
    """Return a self-contained single-file HTML MCP App (dark forest & gold theme)."""
    override_path = os.environ.get("GW_MCP_APP_HTML")
    if override_path and Path(override_path).is_file():
        return Path(override_path).read_text(encoding="utf-8")

    return Path(__file__).with_name("mcp_app.html").read_text(encoding="utf-8")


def _encode_thumb_data_url(image_path: Path, max_size: int = 220) -> str:
    """Load an image, resize to fit within max_size square, and encode as WebP data URL."""
    with Image.open(image_path) as img:
        converted = img.convert("RGBA") if img.mode in ("RGBA", "LA", "P") else img.convert("RGB")
        converted.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        converted.save(buf, format="WEBP", quality=80, method=4)
        encoded = base64.b64encode(buf.getvalue()).decode("ascii")
        return f"data:image/webp;base64,{encoded}"


def _find_thumb_path(settings: Settings, kind: str, slug: str) -> Path | None:
    """Safely locate a PNG/WebP thumbnail inside allowed asset or portrait directories."""
    if kind not in _THUMB_KIND_FOLDERS:
        raise ValueError(f"Invalid image kind {kind!r}. Expected creature, character, or item.")
    cleaned_slug = slug.strip().lower()
    if not cleaned_slug or not _SAFE_THUMB_SLUG_RE.match(cleaned_slug):
        raise ValueError(f"Invalid image slug {slug!r}.")

    search_dirs: list[Path] = []
    if kind == "character":
        search_dirs.append(settings.characters_dir / "portraits")
    search_dirs.append(settings.images_dir / _THUMB_KIND_FOLDERS[kind])

    for base_dir in search_dirs:
        if not base_dir.is_dir():
            continue
        base_resolved = base_dir.resolve()
        for ext in (".webp", ".png"):
            candidate = (base_resolved / f"{cleaned_slug}{ext}").resolve()
            if candidate.parent == base_resolved and candidate.is_file():
                return candidate
    return None


def create_mcp_server(settings: Settings | None = None) -> MCPServer:
    """Build and configure the Gamma World v2 MCP App server."""
    resolved = settings if settings is not None else load_settings()
    game_data = load_game_data(resolved.data_dir)
    store = CharacterStore(
        characters_dir=resolved.characters_dir,
        legacy_characters_dir=resolved.legacy_characters_dir,
        game_data=game_data,
        images_dir=resolved.images_dir,
    )
    workshop_store = WorkshopStore(resolved.workshop_dir)

    def _resolve_creature(slug: str) -> dict[str, Any]:
        creature = engine_get_creature(game_data, slug)
        if creature is not None:
            return creature
        try:
            custom = workshop_store.get_creature(slug)
        except ValueError:
            custom = None
        if custom is not None:
            return custom
        raise ValueError(f"Creature '{slug}' not found.")

    mcp = MCPServer(
        name="gamma-world",
        instructions=(
            "Gamma World 1st Edition (1978) Companion MCP server. "
            "Use open_gamma_world to launch the interactive UI in the side pane or sidebar, "
            "or call creature and character tools directly."
        ),
    )

    @mcp.resource(
        APP_URI,
        name="Gamma World Companion App",
        mime_type="text/html;profile=mcp-app",
        meta={"ui": {"prefersBorder": False}},
    )
    def gamma_world_app_html() -> str:
        return _render_mcp_app_html()

    @mcp.tool(
        name="open_gamma_world",
        title="Gamma World",
        description="Open the Gamma World 1E interactive Companion UI (bestiary, character generator, and playable sheets).",
        meta=PANE_META,
    )
    def open_gamma_world(
        tab: str = "characters",
        character_id: str | None = None,
        creature_slug: str | None = None,
    ) -> dict[str, Any]:
        characters = [c.model_dump(mode="json") for c in store.list_characters()]
        return {
            "version": __version__,
            "active_tab": tab,
            "character_id": character_id,
            "creature_slug": creature_slug,
            "creature_count": len(game_data.creatures),
            "character_count": len(characters),
            "characters": characters,
        }

    @mcp.tool(
        name="list_creatures",
        title="List Gamma World Creatures",
        description="List or search creatures from the 1978 Gamma World 1E bestiary.",
        meta=APP_AND_MODEL_META,
    )
    def list_creatures(q: str | None = None, species: str | None = None) -> dict[str, Any]:
        matches = engine_list_creatures(game_data, query=q, species=species)
        return {"count": len(matches), "creatures": matches}

    @mcp.tool(
        name="get_creature",
        title="Get Gamma World Creature",
        description="Retrieve full 1E stats, description, and special abilities for a creature by slug.",
        meta=APP_AND_MODEL_META,
    )
    def get_creature(slug: str) -> dict[str, Any]:
        creature = engine_get_creature(game_data, slug)
        if creature is None:
            raise ValueError(f"Creature '{slug}' not found.")
        return {"creature": creature}

    @mcp.tool(
        name="roll_encounter",
        title="Roll Creature Encounter",
        description="Roll number appearing and individual Hit Points (d6 per HD) for a Gamma World creature.",
        meta=APP_AND_MODEL_META,
    )
    def roll_encounter(
        slug: str,
        wild: bool = False,
        seed: int | None = None,
    ) -> dict[str, Any]:
        creature = engine_get_creature(game_data, slug)
        if creature is None:
            raise ValueError(f"Creature '{slug}' not found.")
        rng = random.Random(seed) if seed is not None else random.Random()
        return roll_creature_encounter(creature, rng=rng, wild=wild)

    @mcp.tool(
        name="generate_character",
        title="Generate 1E Character",
        description="Roll a 1978 Gamma World 1E character (PSH, Humanoid, or Mutated Animal) with derived modifiers.",
        meta=APP_AND_MODEL_META,
    )
    def generate_character(
        name: str = "",
        character_type: str = "Humanoid",
        base_animal_species: str | None = None,
        attribute_method: str = "4d6_drop_lowest",
        mutation_method: str = "method_1",
        choose_defects: bool = False,
        seed: int | None = None,
    ) -> dict[str, Any]:
        req = GenerateCharacterRequest(
            name=name,
            character_type=CharacterType(character_type),
            base_animal_species=base_animal_species,
            attribute_method=AttributeRollMethod(attribute_method),
            mutation_method=MutationSelectionMethod(mutation_method),
            choose_defects=choose_defects,
            seed=seed,
        )
        rng = random.Random(seed) if seed is not None else random.Random()
        result = engine_generate_character(req, game_data, rng=rng)
        return result.model_dump(mode="json")

    @mcp.tool(
        name="app_finalize_character",
        title="Finalize Character Mutations",
        description="App-only tool to finalize pending Method 1/2 mutation and defect choices into a playable CharacterSheet.",
        meta=APP_ONLY_META,
    )
    def app_finalize_character(
        intermediate: dict[str, Any],
        selections: dict[str, str],
    ) -> dict[str, Any]:
        req = FinalizeCharacterRequest.model_validate(
            {"intermediate": intermediate, "selections": selections}
        )
        sheet = engine_finalize_character(req, game_data)
        return {"character": sheet.model_dump(mode="json")}

    @mcp.tool(
        name="list_characters",
        title="List Saved Characters",
        description="List all saved Gamma World v2 characters with optional search or type filter.",
        meta=APP_AND_MODEL_META,
    )
    def list_characters(q: str | None = None, character_type: str | None = None) -> dict[str, Any]:
        items = [c.model_dump(mode="json") for c in store.list_characters(query=q, character_type=character_type)]
        return {"count": len(items), "characters": items}

    @mcp.tool(
        name="save_character",
        title="Save Character",
        description="Persist a generated or edited Gamma World character sheet to the v2 roster.",
        meta=APP_AND_MODEL_META,
    )
    def save_character(
        character: dict[str, Any],
        portrait_base64: str | None = None,
    ) -> dict[str, Any]:
        sheet = CharacterSheet.model_validate(character)
        saved = store.save_character(sheet, portrait_base64=portrait_base64)
        return {"character": saved.model_dump(mode="json")}

    @mcp.tool(
        name="update_character",
        title="Update Character Play Sheet",
        description="Update live play-sheet fields (HP, AC, XP, domars, gold, stage_id, notes, backstory, portrait) for a saved character.",
        meta=APP_AND_MODEL_META,
    )
    def update_character(
        char_id: str,
        current_hp: int | None = None,
        max_hp: int | None = None,
        armor_class: int | None = None,
        xp: int | None = None,
        domars: int | None = None,
        gold: int | None = None,
        stage_id: int | None = None,
        notes: str | None = None,
        backstory: str | None = None,
        portrait_base64: str | None = None,
    ) -> dict[str, Any]:
        patch_data = {
            k: v
            for k, v in {
                "current_hp": current_hp,
                "max_hp": max_hp,
                "armor_class": armor_class,
                "xp": xp,
                "domars": domars,
                "gold": gold,
                "stage_id": stage_id,
                "notes": notes,
                "backstory": backstory,
                "portrait_base64": portrait_base64,
            }.items()
            if v is not None
        }
        updated = store.update_character(char_id, CharacterUpdateRequest(**patch_data))
        if updated is None:
            raise ValueError(f"Character '{char_id}' not found.")
        return {"character": updated.model_dump(mode="json")}

    @mcp.tool(
        name="get_character_prompts",
        title="Get Character AI Prompts",
        description="Build ready-to-use 1E backstory and portrait art prompts for a saved character.",
        meta=APP_AND_MODEL_META,
    )
    def get_character_prompts(char_id: str) -> dict[str, Any]:
        sheet = store.get_character(char_id)
        if sheet is None:
            raise ValueError(f"Character '{char_id}' not found.")
        return {
            "char_id": char_id,
            "name": sheet.name,
            "backstory_prompt": build_backstory_prompt(sheet, world_backstory=game_data.backstory),
            "portrait_prompt": build_portrait_prompt(sheet),
        }

    @mcp.tool(
        name="roll_salvage_artifact",
        title="Roll Ancient Salvage",
        description="Roll 1d100 on the 1978 Gamma World salvage table with 2d6 condition and a spoiler-free 2471 mystery description prompt.",
        meta=APP_AND_MODEL_META,
    )
    def roll_salvage_artifact(seed: int | None = None) -> dict[str, Any]:
        rng = random.Random(seed) if seed is not None else random.Random()
        salvage = roll_salvage(rng=rng, data=game_data)
        condition = roll_artifact_condition(rng=rng, data=game_data)
        item = salvage.get("matched_item")
        mystery_prompt = (
            build_mystery_artifact_prompt(item, condition=condition) if item else ""
        )
        return {
            "salvage": salvage,
            "condition": condition,
            "mystery_prompt": mystery_prompt,
        }

    @mcp.tool(
        name="step_artifact_examination",
        title="Step Artifact Examination Chart",
        description="Execute one 1978 Examination Flowchart step (Chart A, B, or C) using Intelligence and optional Genius Capability.",
        meta=APP_AND_MODEL_META,
    )
    def step_artifact_examination(
        chart_id: str = "A",
        current_node: str = "S",
        in_score: int = 12,
        has_genius_capability: bool = False,
        seed: int | None = None,
    ) -> dict[str, Any]:
        rng = random.Random(seed) if seed is not None else random.Random()
        return step_examination(
            game_data,
            chart_id=chart_id,
            current_node=current_node,
            in_score=in_score,
            has_genius_capability=has_genius_capability,
            rng=rng,
        )

    @mcp.tool(
        name="generate_mutant_creature",
        title="Generate Mutant Creature or Sentient Plant",
        description="Generate a 1-10 generation 1978 mutant animal, humanoid, or sentient plant with mutations, stats, and portrait prompt.",
        meta=APP_AND_MODEL_META,
    )
    def generate_mutant_creature(
        base_type: str = "plant",
        generations: int | None = None,
        base_species: str | None = None,
        seed: int | None = None,
    ) -> dict[str, Any]:
        rng = random.Random(seed) if seed is not None else random.Random()
        return engine_generate_mutant_creature(
            game_data,
            base_type=base_type,
            generations=generations,
            base_species=base_species,
            rng=rng,
        )

    @mcp.tool(
        name="roll_wilderness_encounter",
        title="Roll Wilderness Encounter",
        description="Roll 1d20 on the 1978 7-terrain Encounters Table (clear, woods, desert, mountains, swamp, ruins, radioactive).",
        meta=APP_AND_MODEL_META,
    )
    def roll_wilderness_encounter(
        terrain: str = "ruins",
        seed: int | None = None,
    ) -> dict[str, Any]:
        rng = random.Random(seed) if seed is not None else random.Random()
        return roll_terrain_encounter(game_data, terrain=terrain, rng=rng)

    @mcp.tool(
        name="resolve_hazard",
        title="Resolve Poison or Radiation Matrix",
        description="Resolve a 1978 Poison or Radiation Matrix check (intensity 3-18 vs constitution 3-18), with automatic mutation rolls on Radiation M results.",
        meta=APP_AND_MODEL_META,
    )
    def resolve_hazard(
        hazard_type: str = "radiation",
        intensity: int = 8,
        constitution: int = 10,
        seed: int | None = None,
    ) -> dict[str, Any]:
        rng = random.Random(seed) if seed is not None else random.Random()
        if hazard_type.lower() == "poison":
            return resolve_poison(game_data, intensity=intensity, constitution=constitution, rng=rng)
        return resolve_radiation(
            game_data,
            intensity=intensity,
            constitution=constitution,
            roll_mutation_on_m=True,
            rng=rng,
        )

    @mcp.tool(
        name="start_combat_encounter",
        title="Start Combat Encounter",
        description="Start a 1978 Gamma World combat encounter between a creature slug and an optional saved character ID.",
        meta=APP_AND_MODEL_META,
    )
    def start_combat_encounter(
        creature_slug: str,
        char_id: str | None = None,
        wild: bool = False,
        seed: int | None = None,
    ) -> dict[str, Any]:
        rng = random.Random(seed) if seed is not None else random.Random()
        sheet = store.get_character(char_id) if char_id else None
        creature = _resolve_creature(creature_slug)
        return engine_start_combat(
            game_data,
            creature_slug=creature_slug,
            character=sheet,
            wild=wild,
            rng=rng,
            custom_creature=creature,
        )

    # --- App-only UI helper tools (visibility: ["app"]) ---

    @mcp.tool(
        name="app_get_character",
        title="Get Full Character Sheet (App UI)",
        description="Fetch a full CharacterSheet dictionary for the MCP App UI.",
        meta=APP_ONLY_META,
    )
    def app_get_character(char_id: str) -> dict[str, Any]:
        safe_id = validate_char_id(char_id)
        sheet = store.get_character(safe_id)
        if sheet is None:
            raise ValueError(f"Character '{safe_id}' not found.")
        return {
            "character": sheet.model_dump(mode="json"),
            "experience_status": get_experience_status(sheet),
        }

    @mcp.tool(
        name="app_get_image_thumb",
        title="Get Thumbnail Data URL (App UI)",
        description="Return a 220px max-dimension WebP data URL for a creature, character, or item asset.",
        meta=APP_ONLY_META,
    )
    def app_get_image_thumb(kind: str, slug: str) -> dict[str, Any]:
        path = _find_thumb_path(resolved, kind=kind, slug=slug)
        if path is None:
            return {"data_url": None}
        return {"data_url": _encode_thumb_data_url(path, max_size=220)}

    @mcp.tool(
        name="app_get_artifact_data",
        title="Get Artifact Lab Data (App UI)",
        description="Return 1978 artifacts, categories, examination charts, and common trade items.",
        meta=APP_ONLY_META,
    )
    def app_get_artifact_data() -> dict[str, Any]:
        items_img_dir = resolved.images_dir / "items"
        available_icons = (
            sorted(p.stem for p in items_img_dir.glob("*.webp"))
            if items_img_dir.is_dir()
            else []
        )
        return {
            "items": list_artifacts(game_data),
            "categories": list_artifact_categories(game_data),
            "charts": get_charts_metadata(game_data),
            "common_items": list_common_items(game_data),
            "available_item_icons": available_icons,
        }

    @mcp.tool(
        name="app_get_workshop_data",
        title="Get Workshop Reference Data (App UI)",
        description="Return all 44 plant mutations and all 18 robot archetypes plus design checklist.",
        meta=APP_ONLY_META,
    )
    def app_get_workshop_data() -> dict[str, Any]:
        return {
            "plant_mutations": list_plant_mutations(game_data),
            "robots": list_robot_archetypes(game_data),
        }

    @mcp.tool(
        name="app_build_custom_robot",
        title="Build Custom Robot (App UI)",
        description="Build a custom 1978 Gamma World robotic unit using the Design Checklist.",
        meta=APP_ONLY_META,
    )
    def app_build_custom_robot(
        name: str,
        power_source: str,
        sensors: list[str],
        control_mode: str,
        construction: list[str],
        movement_kph: float,
        weapons: list[str] | None = None,
        security_stage: int = 1,
        seed: int | None = None,
    ) -> dict[str, Any]:
        rng = random.Random(seed) if seed is not None else random.Random()
        return engine_build_custom_robot(
            game_data,
            name=name,
            power_source=power_source,
            sensors=sensors,
            control_mode=control_mode,
            construction=construction,
            movement_kph=movement_kph,
            weapons=weapons,
            security_stage=security_stage,
            rng=rng,
        )

    @mcp.tool(
        name="app_get_referee_reference",
        title="Get Referee Reference Data (App UI)",
        description="Return terrains, 13 alliances, weapon classes, armor classes, and character types.",
        meta=APP_ONLY_META,
    )
    def app_get_referee_reference() -> dict[str, Any]:
        matrices = game_data.matrices if isinstance(game_data.matrices, dict) else {}
        m2 = matrices.get("physical_attack_matrix_2", {})
        return {
            "terrains": list_terrains(game_data),
            "alliances": list_alliances(game_data),
            "alliance_encounter_chance": (
                game_data.alliances.get("encounter_chance", {})
                if isinstance(game_data.alliances, dict)
                else {}
            ),
            "weapon_classes": matrices.get("weapon_classes", []),
            "armor_classes": matrices.get("armor_classes", []),
            "hit_dice_brackets": m2.get("brackets", []),
            "character_types": ["PSH", "Humanoid", "Mutated Animal"],
        }

    @mcp.tool(
        name="app_resolve_reaction",
        title="Resolve NPC Reaction Roll (App UI)",
        description="Roll 2d6 + Charisma + inter-type reaction modifier on the 1978 Reaction Table.",
        meta=APP_ONLY_META,
    )
    def app_resolve_reaction(
        charisma: int,
        pc_type: str = "PSH",
        npc_type: str = "PSH",
        offer_modifier: int = 0,
        seed: int | None = None,
    ) -> dict[str, Any]:
        rng = random.Random(seed) if seed is not None else random.Random()
        return roll_reaction(
            game_data,
            charisma=charisma,
            pc_type=pc_type,
            npc_type=npc_type,
            offer_modifier=offer_modifier,
            rng=rng,
        )

    @mcp.tool(
        name="app_resolve_physical_combat",
        title="Resolve Physical Combat Matrix (App UI)",
        description="Resolve Physical Attack Matrix I (armed) or Matrix II (unarmed creature).",
        meta=APP_ONLY_META,
    )
    def app_resolve_physical_combat(
        mode: str = "matrix1",
        target_ac: int = 10,
        weapon_class: int | None = None,
        attacker_hd: int | str | None = None,
        dx_score: int = 10,
        fatigue_penalty: int = 0,
        seed: int | None = None,
    ) -> dict[str, Any]:
        rng = random.Random(seed) if seed is not None else random.Random()
        if mode == "matrix1":
            if weapon_class is None:
                raise ValueError("weapon_class is required when mode is 'matrix1'.")
            return resolve_physical_attack_m1(
                game_data,
                weapon_class=weapon_class,
                target_ac=target_ac,
                dx_score=dx_score,
                fatigue_penalty=fatigue_penalty,
                rng=rng,
            )
        if attacker_hd is None:
            raise ValueError("attacker_hd is required when mode is 'matrix2'.")
        return resolve_physical_attack_m2(
            game_data,
            attacker_hd=attacker_hd,
            target_ac=target_ac,
            rng=rng,
        )

    @mcp.tool(
        name="app_resolve_mental_combat",
        title="Resolve Mental Combat Matrix (App UI)",
        description="Resolve a psionic attack on the 1978 Mental Attack Matrix.",
        meta=APP_ONLY_META,
    )
    def app_resolve_mental_combat(
        attacker_ms: int,
        defender_ms: int,
        seed: int | None = None,
    ) -> dict[str, Any]:
        rng = random.Random(seed) if seed is not None else random.Random()
        return resolve_mental_attack(
            game_data,
            attacker_ms=attacker_ms,
            defender_ms=defender_ms,
            rng=rng,
        )

    @mcp.tool(
        name="app_outfitter_and_equip",
        title="Outfitter, Equip, and Heal (App UI)",
        description="Fetch outfitter catalog, heal a character, or buy/equip/unequip weapons, armor, and shield.",
        meta=APP_ONLY_META,
    )
    def app_outfitter_and_equip(
        action: str,
        char_id: str | None = None,
        item_id: str | None = None,
        spend_domars: bool = False,
        heal_mode: str | None = None,
        seed: int | None = None,
    ) -> dict[str, Any]:
        normalized = action.strip().lower()
        if normalized == "catalog":
            return get_outfitter_catalog(game_data)

        if not char_id:
            raise ValueError(f"char_id is required for action {action!r}.")
        safe_id = validate_char_id(char_id)
        sheet = store.get_character(safe_id)
        if sheet is None:
            raise ValueError(f"Character '{safe_id}' not found.")

        if normalized == "heal":
            rng = random.Random(seed) if seed is not None else random.Random()
            result = heal_character(sheet, mode=heal_mode or "rest_day", rng=rng)
            saved = store.update_character(
                sheet.id or safe_id,
                CharacterUpdateRequest(current_hp=result["current_hp"]),
            )
            return {
                **result,
                "character": saved.model_dump(mode="json") if saved is not None else None,
            }

        if normalized in {
            "equip_weapon",
            "unequip_weapon",
            "equip_armor",
            "unequip_armor",
            "toggle_shield",
        }:
            updated = equip_item_on_character(
                sheet,
                game_data,
                item_id=item_id,
                action=normalized,
                spend_domars=spend_domars,
            )
            saved_sheet = store.save_character(updated)
            return {"character": saved_sheet.model_dump(mode="json")}

        raise ValueError(f"Unsupported outfitter action {action!r}.")

    @mcp.tool(
        name="app_combat_action",
        title="Combat Arena Action (App UI)",
        description="Resolve player weapon attack, mental attack, monster turn, or combat aftermath.",
        meta=APP_ONLY_META,
    )
    def app_combat_action(
        action: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        normalized = action.strip().lower()
        seed = payload.get("seed")
        rng = random.Random(seed) if seed is not None else random.Random()

        if normalized == "player_attack":
            char_id = payload.get("char_id")
            stored_sheet: CharacterSheet | None = None
            if char_id:
                safe_id = validate_char_id(str(char_id))
                stored_sheet = store.get_character(safe_id)
                if stored_sheet is None:
                    raise ValueError(f"Character '{safe_id}' not found.")
                character = stored_sheet
            elif payload.get("character"):
                character = CharacterSheet.model_validate(payload["character"])
            else:
                raise ValueError("Either char_id or character must be provided.")

            weapon_data = payload.get("weapon")
            weapon: EquippedWeapon | None = (
                EquippedWeapon.model_validate(weapon_data) if weapon_data else None
            )
            if weapon is None and payload.get("weapon_id"):
                target_id = str(payload["weapon_id"]).strip().lower()
                weapon = next(
                    (w for w in character.equipped_weapons if w.id.lower() == target_id),
                    None,
                )
                if weapon is None and character.equipped_armor is not None:
                    armor_rule = (
                        get_artifact_combat_rule(character.equipped_armor.id)
                        or get_artifact_combat_rule(character.equipped_armor.name)
                    )
                    built_in = armor_rule.get("built_in_weapon") if armor_rule else None
                    if isinstance(built_in, dict) and str(built_in.get("id", "")).strip().lower() == target_id:
                        weapon = EquippedWeapon.model_validate(built_in)
            if weapon is None:
                weapon = EquippedWeapon(
                    id="improvised-club",
                    name="Improvised Club",
                    weapon_class=1,
                    damage_dice="1d6",
                    is_ranged=False,
                    is_powered=False,
                    fatigue_key="Club",
                )

            result = resolve_player_weapon_attack(
                game_data,
                character=character,
                weapon=weapon,
                target_ac=int(payload["target_ac"]),
                target_hp=int(payload["target_hp"]),
                target_cn=int(payload.get("target_cn", 10)),
                melee_round=int(payload.get("melee_round", 1)),
                fatigue_round=(
                    int(payload["fatigue_round"])
                    if payload.get("fatigue_round") is not None
                    else None
                ),
                fatigue_relief=int(payload.get("fatigue_relief", 0)),
                ps_bonus=int(payload.get("ps_bonus", 0)),
                dx_bonus=int(payload.get("dx_bonus", 0)),
                target_immunities=payload.get("target_immunities"),
                target_name=str(payload.get("target_name") or "the target"),
                will_force_active=bool(payload.get("will_force_active", False)),
                mental_physical_double=bool(payload.get("mental_physical_double", False)),
                intuition_active=bool(payload.get("intuition_active", True)),
                rng=rng,
            )

            if (
                stored_sheet is not None
                and payload.get("save_ammo", True)
                and result["shots_remaining"] != weapon.shots_remaining
            ):
                updated_weapons = [
                    w.model_copy(update={"shots_remaining": result["shots_remaining"]})
                    if w.id == weapon.id
                    else w
                    for w in stored_sheet.equipped_weapons
                ]
                store.update_character(
                    stored_sheet.id or str(char_id),
                    CharacterUpdateRequest(equipped_weapons=updated_weapons),
                )
            return result

        if normalized == "player_physical":
            char_id = payload.get("char_id")
            if char_id:
                safe_id = validate_char_id(str(char_id))
                character = store.get_character(safe_id)
                if character is None:
                    raise ValueError(f"Character '{safe_id}' not found.")
            elif payload.get("character"):
                character = CharacterSheet.model_validate(payload["character"])
            else:
                raise ValueError("Either char_id or character must be provided.")

            return resolve_player_physical_power(
                game_data,
                character=character,
                mutation_name=str(payload["mutation_name"]),
                target_ac=int(payload.get("target_ac", 10)),
                target_hp=int(payload.get("target_hp", 10)),
                target_cn=int(payload.get("target_cn", 10)),
                target_name=str(payload.get("target_name") or "the target"),
                target_immunities=payload.get("target_immunities"),
                living_monsters=payload.get("living_monsters"),
                melee_round=int(payload.get("melee_round", 1)),
                used_powers=payload.get("used_powers"),
                rng=rng,
            )

        if normalized == "player_mental":
            char_id = payload.get("char_id")
            if char_id:
                safe_id = validate_char_id(str(char_id))
                character = store.get_character(safe_id)
                if character is None:
                    raise ValueError(f"Character '{safe_id}' not found.")
            elif payload.get("character"):
                character = CharacterSheet.model_validate(payload["character"])
            else:
                raise ValueError("Either char_id or character must be provided.")

            return resolve_player_mental_attack(
                game_data,
                character=character,
                mutation_name=str(payload["mutation_name"]),
                target_ms=int(payload["target_ms"]),
                target_hp=int(payload["target_hp"]),
                melee_round=int(payload.get("melee_round", 1)),
                last_mental_blast_round=(
                    int(payload["last_mental_blast_round"])
                    if payload.get("last_mental_blast_round") is not None
                    else None
                ),
                target_immunities=payload.get("target_immunities"),
                target_name=str(payload.get("target_name") or "the target"),
                used_powers=payload.get("used_powers"),
                concentration_streak=int(payload.get("concentration_streak", 1)),
                living_monsters=payload.get("living_monsters"),
                ms_bonus=int(payload.get("ms_bonus", 0)),
                character_hp=(
                    int(payload["character_hp"])
                    if payload.get("character_hp") is not None
                    else None
                ),
                character_max_hp=(
                    int(payload["character_max_hp"])
                    if payload.get("character_max_hp") is not None
                    else None
                ),
                rng=rng,
            )

        if normalized == "monster_turn":
            creature_slug = str(payload["creature_slug"])
            creature = _resolve_creature(creature_slug)

            char_id = payload.get("char_id")
            stored_sheet = None
            stored_mods: dict[str, Any] | None = None
            if char_id:
                safe_id = validate_char_id(str(char_id))
                stored_sheet = store.get_character(safe_id)
                if stored_sheet is None:
                    raise ValueError(f"Character '{safe_id}' not found.")
                stored_mods = compute_character_combat_modifiers(stored_sheet)

            char_ac = (
                int(payload["character_ac"])
                if payload.get("character_ac") is not None
                else (stored_sheet.armor_class if stored_sheet is not None else 10)
            )
            char_cn = (
                int(payload["character_cn"])
                if payload.get("character_cn") is not None
                else (stored_sheet.attributes.constitution if stored_sheet is not None else 10)
            )
            char_hp = (
                int(payload["character_hp"])
                if payload.get("character_hp") is not None
                else (stored_sheet.current_hp if stored_sheet is not None else 20)
            )
            char_max_hp = (
                int(payload["character_max_hp"])
                if payload.get("character_max_hp") is not None
                else (stored_sheet.max_hp if stored_sheet is not None else None)
            )

            char_ms = (
                int(payload["character_ms"])
                if payload.get("character_ms") is not None
                else (
                    int(stored_mods["effective_ms"])
                    if stored_mods is not None
                    else (stored_sheet.attributes.mental_strength if stored_sheet is not None else 10)
                )
            )
            force_field_hp = max(0, int(payload.get("force_field_hp", 0) or 0))
            absorption_hp = max(0, int(payload.get("absorption_hp", 0) or 0))
            leeched_hp = max(0, int(payload.get("leeched_hp", 0) or 0))

            carapace_defense = (
                bool(payload["has_total_carapace"])
                if payload.get("has_total_carapace") is not None
                else (
                    has_total_carapace(stored_sheet.physical_mutations)
                    if stored_sheet is not None
                    else False
                )
            )
            phys_refl = (
                bool(payload["has_physical_reflection"])
                if payload.get("has_physical_reflection") is not None
                else (bool(stored_mods["has_physical_reflection"]) if stored_mods is not None else None)
            )
            ment_refl = (
                bool(payload["has_mental_reflection"])
                if payload.get("has_mental_reflection") is not None
                else (bool(stored_mods["has_mental_reflection"]) if stored_mods is not None else None)
            )
            hemophilia = (
                bool(payload["has_hemophilia"])
                if payload.get("has_hemophilia") is not None
                else (bool(stored_mods["has_hemophilia"]) if stored_mods is not None else None)
            )
            no_poison_res = (
                bool(payload["has_no_poison_resistance"])
                if payload.get("has_no_poison_resistance") is not None
                else (bool(stored_mods["has_no_poison_resistance"]) if stored_mods is not None else None)
            )
            regen = (
                int(payload["regen_per_turn"])
                if payload.get("regen_per_turn") is not None
                else (int(stored_mods["regen_per_turn"]) if stored_mods is not None else None)
            )
            dmg_mult = (
                float(payload["incoming_damage_mult"])
                if payload.get("incoming_damage_mult") is not None
                else (float(stored_mods["incoming_damage_mult"]) if stored_mods is not None else None)
            )
            char_name = str(
                payload.get("character_name")
                or (stored_sheet.name if stored_sheet is not None else "the explorer")
            )

            result = resolve_monster_turn(
                game_data,
                creature=creature,
                living_monsters=list(payload.get("living_monsters", [])),
                total_initial_count=int(payload["total_initial_count"]),
                character_ac=char_ac,
                character_cn=char_cn,
                character_hp=char_hp,
                has_total_carapace_defense=carapace_defense,
                character_ms=char_ms,
                force_field_hp=force_field_hp,
                character_name=char_name,
                absorption_hp=absorption_hp,
                leeched_hp=leeched_hp,
                character_max_hp=char_max_hp,
                character_bleeding=bool(payload.get("character_bleeding", False)),
                evasion_penalty=int(payload.get("evasion_penalty", 0) or 0),
                ac_buff_bonus=int(payload.get("ac_buff_bonus", 0) or 0),
                light_wave_active=bool(payload.get("light_wave_active", False)),
                pain_reducer_active=bool(payload.get("pain_reducer_active", False)),
                anti_radiation_active=bool(payload.get("anti_radiation_active", False)),
                energy_cloak_active=bool(payload.get("energy_cloak_active", False)),
                has_physical_reflection=phys_refl,
                has_mental_reflection=ment_refl,
                has_hemophilia=hemophilia,
                has_no_poison_resistance=no_poison_res,
                regen_per_turn=regen,
                incoming_damage_mult=dmg_mult,
                companion_robot=payload.get("companion_robot"),
                rng=rng,
            )

            if stored_sheet is not None and payload.get("save_hp", False):
                store.update_character(
                    stored_sheet.id or str(char_id),
                    CharacterUpdateRequest(current_hp=result["new_character_hp"]),
                )
            return result

        if normalized == "companion_turn":
            return resolve_companion_robot_turn(
                game_data,
                companion_robot=payload.get("companion_robot"),
                living_monsters=list(payload.get("living_monsters", [])),
                target_index=(
                    int(payload["target_index"])
                    if payload.get("target_index") is not None
                    else None
                ),
                explorer_name=str(payload.get("explorer_name") or "Explorer"),
                explorer_hp=int(payload.get("explorer_hp", 10)),
                explorer_max_hp=int(payload.get("explorer_max_hp", 10)),
                medical_patch_used=bool(payload.get("medical_patch_used", False)),
                rng=rng,
            )

        if normalized == "use_inventory":
            char_id = payload.get("char_id")
            stored_sheet = None
            if char_id:
                safe_id = validate_char_id(str(char_id))
                stored_sheet = store.get_character(safe_id)
                if stored_sheet is None:
                    raise ValueError(f"Character '{safe_id}' not found.")
                character = stored_sheet
            elif payload.get("character"):
                character = CharacterSheet.model_validate(payload["character"])
            else:
                raise ValueError("Either char_id or character must be provided.")

            result, updated_char = resolve_inventory_item_use(
                game_data,
                character=character,
                inventory_index=int(payload["inventory_index"]),
                target_ac=int(payload.get("target_ac", 10)),
                target_hp=int(payload.get("target_hp", 10)),
                target_cn=int(payload.get("target_cn", 10)),
                melee_round=int(payload.get("melee_round", 1)),
                ps_bonus=int(payload.get("ps_bonus", 0)),
                dx_bonus=int(payload.get("dx_bonus", 0)),
                target_immunities=payload.get("target_immunities"),
                target_name=str(payload.get("target_name") or "the target"),
                living_monsters=payload.get("living_monsters"),
                active_conditions=payload.get("active_conditions"),
                check_malfunction=bool(payload.get("check_malfunction", False)),
                rng=rng,
            )
            if stored_sheet is not None and payload.get("save_changes", True):
                saved = store.save_character(updated_char)
                result["character"] = saved.model_dump(mode="json")
            return result

        if normalized == "incapacitated_turn":
            char_id = payload.get("char_id")
            stored_sheet = None
            if char_id:
                safe_id = validate_char_id(str(char_id))
                stored_sheet = store.get_character(safe_id)
                if stored_sheet is None:
                    raise ValueError(f"Character '{safe_id}' not found.")
            char_name = str(
                payload.get("character_name")
                or (stored_sheet.name if stored_sheet is not None else "Explorer")
            )
            return resolve_incapacitated_turn(
                character_name=char_name,
                turns_remaining=int(payload.get("turns_remaining", 1)),
                melee_round=int(payload.get("melee_round", 1)),
                rng=rng,
            )

        if normalized == "rest_turn":
            char_id = payload.get("char_id")
            stored_sheet = None
            if char_id:
                safe_id = validate_char_id(str(char_id))
                stored_sheet = store.get_character(safe_id)
                if stored_sheet is None:
                    raise ValueError(f"Character '{safe_id}' not found.")
            char_name = str(
                payload.get("character_name")
                or (stored_sheet.name if stored_sheet is not None else "Explorer")
            )
            base_ps = (
                int(payload["physical_strength"])
                if payload.get("physical_strength") is not None
                else (stored_sheet.attributes.physical_strength if stored_sheet is not None else 10)
            )
            weapon_data = payload.get("weapon")
            weapon = EquippedWeapon.model_validate(weapon_data) if weapon_data else None
            if weapon is None and payload.get("weapon_id") and stored_sheet is not None:
                target_id = str(payload["weapon_id"]).strip().lower()
                weapon = next(
                    (w for w in stored_sheet.equipped_weapons if w.id.lower() == target_id),
                    None,
                )
            return resolve_player_rest_turn(
                game_data,
                character_name=char_name,
                melee_round=int(payload.get("melee_round", 1)),
                fatigue_round=int(payload.get("fatigue_round", payload.get("melee_round", 1))),
                weapon=weapon,
                physical_strength=base_ps + int(payload.get("ps_bonus", 0)),
                mental_physical_double=bool(payload.get("mental_physical_double", False)),
                rng=rng,
            )

        if normalized == "aftermath":
            aftermath = resolve_combat_aftermath(
                game_data,
                defeated_max_hps=[int(x) for x in payload.get("defeated_max_hps", [])],
                roll_salvage_loot=bool(payload.get("roll_salvage", True)),
                rng=rng,
            )
            saved_sheet: CharacterSheet | None = None
            char_id = payload.get("char_id")
            if char_id and payload.get("save_to_character", True):
                safe_id = validate_char_id(str(char_id))
                sheet = store.get_character(safe_id)
                if sheet is None:
                    raise ValueError(f"Character '{safe_id}' not found.")
                inventory = list(sheet.inventory)
                salvage = aftermath.get("salvage")
                if salvage:
                    matched = salvage.get("matched_item")
                    item_name = (
                        str(matched["name"]) if matched else str(salvage["description"])[:160]
                    )
                    cond = salvage["condition"]["condition"]
                    inventory.append(
                        InventoryItem(
                            name=item_name,
                            quantity=1,
                            notes=f"Combat salvage (d100={salvage['roll']}, Condition: {cond}).",
                        )
                    )
                new_hp = (
                    int(payload["remaining_hp"])
                    if payload.get("remaining_hp") is not None
                    else sheet.current_hp
                )
                updated = sheet.model_copy(
                    update={
                        "xp": sheet.xp + int(aftermath["xp_awarded"]),
                        "current_hp": new_hp,
                        "inventory": inventory,
                    }
                )
                if payload.get("companion_robot_state") is not None:
                    updated = sync_companion_combat_state(
                        updated, payload.get("companion_robot_state")
                    )
                saved_sheet = store.save_character(updated)

            response: dict[str, Any] = {
                **aftermath,
                "saved": saved_sheet is not None,
                "character": saved_sheet.model_dump(mode="json") if saved_sheet is not None else None,
            }
            if saved_sheet is not None:
                response["experience_status"] = get_experience_status(saved_sheet)
            return response

        raise ValueError(f"Unsupported combat action {action!r}.")

    @mcp.tool(
        name="manage_character_experience",
        title="Manage 1978 Character Experience",
        description="Inspect 1978 XP milestones, award session XP, or roll 1d10 on the Experience Bonus Matrix for a saved character.",
        meta=APP_AND_MODEL_META,
    )
    def manage_character_experience(
        char_id: str,
        action: str = "status",
        amount: int | None = None,
        reason: str = "",
        seed: int | None = None,
    ) -> dict[str, Any]:
        safe_id = validate_char_id(char_id)
        sheet = store.get_character(safe_id)
        if sheet is None:
            raise ValueError(f"Character '{safe_id}' not found.")

        normalized = action.strip().lower()
        if normalized == "status":
            return get_experience_status(sheet)
        if normalized == "award":
            if amount is None:
                raise ValueError("amount is required when action is 'award'.")
            res, updated = award_experience(sheet, amount=amount, reason=reason)
            saved = store.save_character(updated)
            return {
                "xp_awarded": res["xp_awarded"],
                "new_xp": saved.xp,
                "reason": res["reason"],
                "experience_status": get_experience_status(saved),
                "character": saved.model_dump(mode="json"),
            }
        if normalized == "roll_bonus":
            rng = random.Random(seed) if seed is not None else random.Random()
            bonus, updated = roll_experience_bonus(sheet, data=game_data, rng=rng)
            saved = store.save_character(updated)
            return {
                "bonus": bonus,
                "experience_status": get_experience_status(saved),
                "character": saved.model_dump(mode="json"),
            }
        raise ValueError(
            f"Unsupported experience action {action!r}. Expected 'status', 'award', or 'roll_bonus'."
        )

    @mcp.tool(
        name="app_expedition_action",
        title="Wasteland Expedition & Survival Action (App UI)",
        description="Execute Wasteland Hex Crawl expedition or survival actions (start, travel, scavenge, camp, resolve_choice, survival_radiation, survival_poison, survival_antidote, survival_medical).",
        meta=APP_ONLY_META,
    )
    def app_expedition_action(
        action: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        normalized = action.strip().lower()
        char_id = payload.get("char_id")
        if not char_id:
            raise ValueError(f"char_id is required for expedition action {action!r}.")
        safe_id = validate_char_id(str(char_id))
        sheet = store.get_character(safe_id)
        if sheet is None:
            raise ValueError(f"Character '{safe_id}' not found.")

        seed = payload.get("seed")
        rng = random.Random(seed) if seed is not None else random.Random()

        if normalized == "start":
            res, updated = start_expedition(
                game_data,
                sheet,
                sector_name=payload.get("sector_name"),
                seed=int(seed) if seed is not None else None,
                rng=rng,
            )
            saved = store.save_character(updated)
            return {**res, "character": saved.model_dump(mode="json")}

        if normalized == "travel":
            if payload.get("target_q") is None or payload.get("target_r") is None:
                raise ValueError("target_q and target_r are required for 'travel'.")
            res, updated = travel_to_hex(
                game_data,
                sheet,
                int(payload["target_q"]),
                int(payload["target_r"]),
                rng=rng,
            )
            saved = store.save_character(updated)
            return {**res, "character": saved.model_dump(mode="json")}

        if normalized == "scavenge":
            res, updated = scavenge_current_hex(game_data, sheet, rng=rng)
            saved = store.save_character(updated)
            return {**res, "character": saved.model_dump(mode="json")}

        if normalized == "camp":
            res, updated = camp_and_rest(game_data, sheet, rng=rng)
            saved = store.save_character(updated)
            return {**res, "character": saved.model_dump(mode="json")}

        if normalized == "resolve_choice":
            choice_id = str(payload.get("choice_id") or "").strip()
            if not choice_id:
                raise ValueError("choice_id is required for 'resolve_choice'.")
            res, updated = resolve_expedition_choice(game_data, sheet, choice_id, rng=rng)
            saved = store.save_character(updated)
            return {**res, "character": saved.model_dump(mode="json")}

        if normalized == "end":
            res, updated = end_expedition(
                sheet,
                reason=payload.get("reason"),
                rng=rng,
            )
            saved = store.save_character(updated)
            return {**res, "character": saved.model_dump(mode="json")}

        if normalized == "combat_return":
            res, updated = record_expedition_combat_return(
                sheet,
                outcome=str(payload.get("outcome") or "fled"),
                creature_name=str(payload.get("creature_name") or "wasteland foe"),
                xp_awarded=int(payload.get("xp_awarded") or 0),
                rng=rng,
            )
            saved = store.save_character(updated)
            return {**res, "character": saved.model_dump(mode="json")}

        if normalized == "survival_radiation":
            intensity = int(payload.get("intensity", 8))
            res, updated = apply_radiation_exposure(
                game_data,
                sheet,
                intensity,
                source=str(payload.get("source") or "Wasteland Radiation"),
                immediate_manifest=bool(payload.get("immediate_manifest", False)),
                use_anti_radiation_serum=bool(payload.get("use_anti_radiation_serum", False)),
                rng=rng,
            )
            flavor_outcome = (
                "defect" if res["outcome"] == "mutational_defect" else str(res["outcome"])
            )
            rolled_mut = res.get("rolled_mutation")
            flavor_line = narrate_radiation_event(
                updated.name or "Explorer",
                intensity,
                flavor_outcome,
                damage=int(res.get("damage_taken") or 0),
                mutation_name=rolled_mut.get("name") if isinstance(rolled_mut, dict) else None,
                is_defect=bool(rolled_mut.get("is_defect")) if isinstance(rolled_mut, dict) else False,
                blocked_by_serum=bool(res.get("blocked_by_serum", False)),
                rng=rng,
            )
            saved = store.save_character(updated)
            return {**res, "flavor_line": flavor_line, "character": saved.model_dump(mode="json")}

        if normalized == "survival_poison":
            intensity = int(payload.get("intensity", 8))
            source = str(payload.get("source") or "Wasteland Venom")
            res, updated = apply_poison_exposure(
                game_data,
                sheet,
                intensity,
                source=source,
                paralytic=bool(payload.get("paralytic", False)),
                rng=rng,
            )
            flavor_outcome = (
                "death_window" if res["outcome"] == "paralytic" else str(res["outcome"])
            )
            flavor_line = narrate_poison_event(
                updated.name or "Explorer",
                intensity,
                flavor_outcome,
                damage=int(res.get("damage_taken") or 0),
                source=source,
                rng=rng,
            )
            saved = store.save_character(updated)
            return {**res, "flavor_line": flavor_line, "character": saved.model_dump(mode="json")}

        if normalized == "survival_antidote":
            raw_int = payload.get("antidote_intensity")
            res, updated = apply_antidote_treatment(
                game_data,
                sheet,
                antidote_intensity=int(raw_int) if raw_int is not None else None,
                use_cur_in_dose=bool(payload.get("use_cur_in_dose", False)),
                hazard_id=payload.get("hazard_id"),
                rng=rng,
            )
            flavor_line = narrate_antidote_treatment(
                updated.name or "Explorer",
                succeeded=bool(res.get("succeeded", False)),
                converted_damage=int(res.get("converted_damage") or 0),
                matched=bool(res.get("matched_intensity", True)),
                used_cur_in=bool(res.get("used_cur_in", False)),
                rng=rng,
            )
            saved = store.save_character(updated)
            return {**res, "flavor_line": flavor_line, "character": saved.model_dump(mode="json")}

        if normalized == "survival_medical":
            device_mode = str(payload.get("device_mode") or "").strip().lower()
            res, updated = apply_advanced_medical_device(
                game_data,
                sheet,
                device_mode,
                consume_from_inventory=bool(payload.get("consume_from_inventory", False)),
                rng=rng,
            )
            explorer_name = updated.name or "Explorer"
            if device_mode == "manifest_mutations":
                manifested = res.get("manifested_mutations") or []
                if manifested:
                    first = manifested[0]
                    flavor_line = narrate_mutation_manifest(
                        explorer_name,
                        str(first.get("name") or "Unknown Mutation"),
                        str(first.get("category") or "physical"),
                        is_defect=bool(first.get("is_defect", False)),
                        rng=rng,
                    )
                else:
                    flavor_line = str(res["summary"])
            else:
                flavor_line = narrate_advanced_medical(
                    explorer_name,
                    device_mode,
                    healed_hp=int(res.get("hp_restored") or 0),
                    cured_count=len(res.get("hazards_cleared") or []),
                    revived=bool(res.get("revived", False)),
                    entering_stasis=bool(res.get("entering_stasis", True)),
                    rng=rng,
                )
            saved = store.save_character(updated)
            return {**res, "flavor_line": flavor_line, "character": saved.model_dump(mode="json")}

        raise ValueError(f"Unsupported expedition action {action!r}.")

    return mcp


def main() -> None:
    server = create_mcp_server()
    server.run()


if __name__ == "__main__":
    main()
