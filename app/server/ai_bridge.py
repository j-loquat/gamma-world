"""Dual-mode AI bridge: Copy-Prompt workflow + optional BYOK Gemini API."""

from __future__ import annotations

import os
from typing import Any, Literal

from dotenv import load_dotenv

from app.engine.characters import CharacterSheet, CharacterType

GEMINI_TEXT_MODEL = "gemini-2.5-flash"

PORTRAIT_STYLE_GUIDE = (
    "Vintage 1978 Gamma World 1st Edition sci-fi field-guide illustration in the style of "
    "the repo's evil-robot.png and bestiary art: crisp hand-inked line weight, muted post-apocalyptic "
    "forest greens, weathered ochre, rusted metal, and warm parchment highlights, painterly gouache "
    "shading, dramatic overcast wilderness or overgrown Ancient ruins landscape behind the character, "
    "no text, no watermarks, no frame border."
)


def _truncate_on_boundary(text: str, max_len: int) -> str:
    """Truncate text cleanly at a paragraph, sentence, or word boundary without mid-word cuts."""
    cleaned = text.strip()
    if len(cleaned) <= max_len:
        return cleaned
    window = cleaned[:max_len]
    para_idx = window.rfind("\n\n")
    if para_idx >= int(max_len * 0.55):
        return window[:para_idx].rstrip()
    for punct in (". ", "! ", "? ", ".\n", "!\n", "?\n"):
        sent_idx = window.rfind(punct)
        if sent_idx >= int(max_len * 0.55):
            return window[: sent_idx + 1].rstrip()
    return window.rsplit(" ", 1)[0].rstrip(" ,;:-") + "..."


def _format_mutations(character: CharacterSheet) -> str:
    lines: list[str] = []
    body_header = (
        "Botanical / Vegetable Mutations:"
        if character.character_type == CharacterType.SENTIENT_PLANT
        else "Physical Mutations:"
    )
    if character.physical_mutations:
        lines.append(body_header)
        for mut in character.physical_mutations:
            tag = " [Defect]" if mut.is_defect else ""
            lines.append(f"- {mut.name}{tag}: {mut.description}")
    else:
        lines.append(f"{body_header} None")

    if character.mental_mutations:
        lines.append("Mental Mutations:")
        for mut in character.mental_mutations:
            tag = " [Defect]" if mut.is_defect else ""
            lines.append(f"- {mut.name}{tag}: {mut.description}")
    else:
        lines.append("Mental Mutations: None")
    return "\n".join(lines)


def build_backstory_prompt(
    character: CharacterSheet,
    world_backstory: str = "",
) -> str:
    """Build a rich, ready-to-paste 1978 Gamma World 1E backstory prompt."""
    name = character.name.strip() or "Unnamed Wanderer"
    species_label = (
        "Base Plant Species"
        if character.character_type == CharacterType.SENTIENT_PLANT
        else "Base Animal Species"
    )
    species_line = (
        f"{species_label}: {character.base_animal_species}\n"
        if character.base_animal_species
        else ""
    )
    attrs = character.attributes
    mods = character.modifiers
    psh_note = (
        "Pure Strain Human advantage: recognized by Ancient robots and security installations.\n"
        if mods.psh_robot_recognition
        else ""
    )
    setting_excerpt = (
        f"\n## Gamma World 2471 Setting Notes\n{_truncate_on_boundary(world_backstory, 2600)}\n"
        if world_backstory.strip()
        else ""
    )

    return (
        "Write a vivid, tabletop-ready 2-4 paragraph character backstory and physical description "
        "for a 1978 Gamma World 1st Edition player character. Ground the prose in the post-apocalyptic "
        "World of 2471 (overgrown Ancient ruins, mutant tribes, cryptic alliances, salvaged tech). "
        "Reflect the character's attribute scores, derived modifiers, mutations, and defects naturally. "
        "Respond with only the character description and backstory.\n\n"
        "## Character Sheet\n"
        f"Name: {name}\n"
        f"Type: {character.character_type.value}\n"
        f"{species_line}"
        f"Hit Points: {character.max_hp} | Armor Class: {character.armor_class} | Starting Domars: {character.domars}\n"
        f"Attributes: MS {attrs.mental_strength}, IN {attrs.intelligence}, DX {attrs.dexterity}, "
        f"CH {attrs.charisma}, CN {attrs.constitution}, PS {attrs.physical_strength}\n"
        f"Derived 1E Modifiers: Artifact Diagram {mods.in_artifact_mod:+d}, "
        f"To-Hit {mods.dx_to_hit_mod:+d}, Melee Damage {mods.ps_damage_mod:+d}, "
        f"Reaction {mods.ch_reaction_mod:+d}, Max Followers {mods.ch_max_followers}, "
        f"Morale {mods.ch_morale_mod:+d}\n"
        f"{psh_note}\n"
        f"{_format_mutations(character)}"
        f"{setting_excerpt}"
    )


def build_portrait_prompt(character: CharacterSheet) -> str:
    """Build a ready-to-paste portrait art prompt matching the bestiary / evil-robot.png style."""
    name = character.name.strip() or "Gamma World Wanderer"
    is_plant = character.character_type == CharacterType.SENTIENT_PLANT
    if is_plant:
        species_part = (
            f" rooted in the form of an awakened {character.base_animal_species}"
            if character.base_animal_species
            else ""
        )
    else:
        species_part = (
            f" mutated from a {character.base_animal_species}"
            if character.base_animal_species
            else ""
        )
    physical_names = [
        f"{m.name}{' (defect)' if m.is_defect else ''}" for m in character.physical_mutations
    ]
    mental_names = [
        f"{m.name}{' (defect)' if m.is_defect else ''}" for m in character.mental_mutations
    ]
    phys_text = ", ".join(physical_names) if physical_names else (
        "no unusual botanical mutations" if is_plant else "no visible physical mutations"
    )
    ment_text = ", ".join(mental_names) if mental_names else "no mental mutations"

    backstory_snippet = _truncate_on_boundary(character.backstory, 900)

    desc_block = (
        f"\nCharacter Appearance & Backstory Reference:\n{backstory_snippet}\n"
        if backstory_snippet
        else ""
    )

    if is_plant:
        body_direction = (
            "Botanical Subject Direction:\n"
            "- Depict a mobile sentient flora adventurer with gnarled bark or woven vine anatomy, "
            "tendril limbs clutching scavenged 2471 gear, and living leaves, thorns, or "
            "bioluminescent blossoms visibly expressing every rolled vegetable mutation.\n"
            "- Frame the specimen against misty overgrown ruins in hand-inked 1978 TSR gouache "
            "illustration style.\n\n"
        )
        mut_label = "Botanical / Vegetable Mutations to depict clearly"
    else:
        body_direction = ""
        mut_label = "Physical Mutations to depict clearly"

    return (
        f"Generate a single square 1:1 character portrait illustration of {name}, a "
        f"{character.character_type.value}{species_part} adventurer in 1978 Gamma World.\n\n"
        f"Art Direction:\n{PORTRAIT_STYLE_GUIDE}\n\n"
        f"{body_direction}"
        "Visual Details:\n"
        f"- {mut_label}: {phys_text}\n"
        f"- Mental Mutations (subtle visual cues if appropriate): {ment_text}\n"
        f"- Key Stats: PS {character.attributes.physical_strength}, "
        f"DX {character.attributes.dexterity}, CN {character.attributes.constitution}, "
        f"CH {character.attributes.charisma}, IN {character.attributes.intelligence}, "
        f"MS {character.attributes.mental_strength}\n"
        "- Include scavenged post-apocalyptic gear suited to Gamma World 2471 and an "
        "atmospheric overgrown Ancient ruins landscape behind the subject."
        f"{desc_block}"
    )


def build_character_prompt(
    character: CharacterSheet,
    kind: Literal["backstory", "portrait"],
    world_backstory: str = "",
) -> str:
    if kind == "portrait":
        return build_portrait_prompt(character)
    return build_backstory_prompt(character, world_backstory=world_backstory)


def _resolve_google_api_key(api_key: str | None = None) -> str:
    """Resolve GOOGLE_API_KEY from explicit arg, environment, or .env without exposing its value."""
    resolved_key = api_key if api_key is not None else os.environ.get("GOOGLE_API_KEY")
    if not resolved_key:
        load_dotenv(override=False)
        resolved_key = os.environ.get("GOOGLE_API_KEY")
    return (resolved_key or "").strip()


def is_byok_configured(api_key: str | None = None) -> bool:
    """Return True iff a non-empty GOOGLE_API_KEY is available for optional BYOK Gemini calls."""
    return bool(_resolve_google_api_key(api_key))


def build_chronicle_recap_prompt(
    character: CharacterSheet,
    chronicle: dict[str, Any],
) -> str:
    """Build a ready-to-paste 1978 Gamma World pulp paperback chronicle prompt."""
    explorer = chronicle.get("explorer") or {}
    campaign = chronicle.get("campaign") or {}
    stats = chronicle.get("stats") or {}
    factions = chronicle.get("factions") or []
    sectors = chronicle.get("sectors") or []
    nemeses = chronicle.get("nemeses") or []
    companion = chronicle.get("companion_robot")
    motor_pool = chronicle.get("motor_pool") or {}
    highlights = chronicle.get("journal_highlights") or []
    epilogue = campaign.get("epilogue") if isinstance(campaign.get("epilogue"), dict) else None

    name = str(explorer.get("name") or character.name or "Unnamed Wanderer").strip()
    char_type = str(explorer.get("character_type") or character.character_type.value)
    species = str(explorer.get("base_animal_species") or character.base_animal_species or "").strip()
    species_line = f"Species: {species}\n" if species else ""

    faction_lines = (
        "\n".join(
            f"- {fac['name']}: {fac['standing']} ({int(fac.get('reputation', 0)):+d})"
            for fac in factions[:8]
        )
        or "- None recorded"
    )
    sector_lines = (
        "\n".join(
            f"- {sec['sector_name']} ({'Vault Cleared' if sec.get('vault_cleared') else 'Visited'})"
            + (f" — Boon: {sec['boon_name']}" if sec.get("boon_name") else "")
            for sec in sectors[:8]
        )
        or "- None recorded"
    )
    nemesis_lines = (
        "\n".join(
            f"- {nem['display_name']} [{nem.get('status', 'roaming')}, "
            f"{nem.get('grudge_label', 'Rival')}, {int(nem.get('bounty_domars', 0))} Domars]"
            + (f" (Scars: {', '.join(nem['scars'])})" if nem.get("scars") else "")
            for nem in nemeses[:6]
        )
        or "- None recorded"
    )
    comp_line = (
        f"{companion.get('name', 'Companion Robot')} ({companion.get('tier', 'Unit')}, "
        f"HP {companion.get('current_hp', 0)}/{companion.get('max_hp', 0)})"
        if isinstance(companion, dict)
        else "None"
    )
    vehicles = motor_pool.get("vehicles") or []
    vehicle_line = (
        ", ".join(
            f"{v.get('name', 'Rig')} ({v.get('condition', 'Good')})"
            for v in vehicles[:6]
            if isinstance(v, dict)
        )
        or "On foot"
    )
    highlight_lines = (
        "\n".join(
            f"- Day {h.get('day', '?')}: {h.get('title') or h.get('event_type') or 'Event'} — "
            f"{_truncate_on_boundary(str(h.get('flavor') or h.get('mechanics') or ''), 180)}"
            for h in highlights[-12:]
            if isinstance(h, dict)
        )
        or "- No journal entries recorded yet."
    )
    epilogue_block = (
        f"\n## Epilogue\nHeadline: {epilogue.get('headline', '')}\n"
        f"Title Earned: {epilogue.get('victor_title', '')}\n"
        f"Summary: {_truncate_on_boundary(str(epilogue.get('narrative') or ''), 500)}\n"
        if epilogue
        else ""
    )
    titles = ", ".join(str(t) for t in (explorer.get("explorer_titles") or [])) or "None"
    code_label = f" ({campaign['preset_code']})" if campaign.get("preset_code") else ""

    return (
        "Write a thrilling 3-4 paragraph 1978 Gamma World paperback back-cover and campaign "
        "chronicle recap in vintage TSR pulp sci-fi prose. Ground every beat strictly in the "
        "verified facts below — do not invent new companions, vehicles, or defeated foes. "
        "Respond with only the finished adventure chronicle.\n\n"
        "## Explorer\n"
        f"Name: {name}\n"
        f"Type: {char_type}\n"
        f"{species_line}"
        f"XP: {int(explorer.get('xp', character.xp)):,} | "
        f"HP: {explorer.get('current_hp', character.current_hp)}/{explorer.get('max_hp', character.max_hp)} | "
        f"AC: {explorer.get('armor_class', character.armor_class)}\n"
        f"Titles: {titles}\n"
        f"{_format_mutations(character)}\n\n"
        "## Campaign Cartridge\n"
        f"Title: {campaign.get('title', 'Independent Wasteland Career')}{code_label}\n"
        f"Act / Day: {campaign.get('act_title', 'Free Roam — 2471 AD')} (Day {campaign.get('campaign_day', 0)})\n"
        f"Timeline: {campaign.get('ng_plus_label', 'Standard Timeline')}"
        + (f" | Seed: {campaign['seed_code']}" if campaign.get("seed_code") else "")
        + "\n\n"
        "## Campaign Telemetry\n"
        f"Expeditions: {stats.get('expeditions_completed', 0)} | "
        f"Vaults Breached: {stats.get('vaults_breached', 0)} | "
        f"Combats Won: {stats.get('combats_won', 0)} | "
        f"Relics Identified: {stats.get('relics_identified', 0)} | "
        f"Sieges Won: {stats.get('sieges_won', 0)} | "
        f"Lore Slates: {stats.get('unlocked_lore_count', 0)}/{stats.get('total_lore_count', 0)}\n"
        f"Companion Robot: {comp_line}\n"
        f"Motor Pool: {vehicle_line}\n\n"
        f"## Cryptic Alliances\n{faction_lines}\n\n"
        f"## Frontier Sectors\n{sector_lines}\n\n"
        f"## Wasteland Nemeses\n{nemesis_lines}\n\n"
        f"## Journal Highlights\n{highlight_lines}\n"
        f"{epilogue_block}"
    )


async def generate_backstory_byok(
    character: CharacterSheet,
    world_backstory: str = "",
    api_key: str | None = None,
) -> tuple[bool, dict[str, Any]]:
    """Optionally call Gemini 2.5 Flash if GOOGLE_API_KEY is configured, else return copy_prompt payload."""
    prompt = build_backstory_prompt(character, world_backstory=world_backstory)
    resolved_key = _resolve_google_api_key(api_key)

    if not resolved_key:
        return False, {
            "mode": "copy_prompt",
            "detail": (
                "GOOGLE_API_KEY is not configured. Copy the prompt below into your preferred AI tool, "
                "then paste the generated backstory back into the character sheet."
            ),
            "prompt": prompt,
        }

    try:
        from google import genai

        client = genai.Client(api_key=resolved_key)
        response = await client.aio.models.generate_content(
            model=GEMINI_TEXT_MODEL,
            contents=[prompt],
        )
        text = (getattr(response, "text", None) or "").strip()
        if not text:
            return False, {
                "mode": "copy_prompt",
                "detail": "Gemini API returned an empty response. Use Copy Prompt mode instead.",
                "prompt": prompt,
            }
        return True, {
            "mode": "gemini_api",
            "model": GEMINI_TEXT_MODEL,
            "backstory": text,
        }
    except Exception as exc:
        return False, {
            "mode": "copy_prompt",
            "detail": f"Gemini API call failed ({type(exc).__name__}). Use Copy Prompt mode instead.",
            "prompt": prompt,
        }


async def generate_chronicle_recap_byok(
    character: CharacterSheet,
    chronicle: dict[str, Any],
    api_key: str | None = None,
) -> tuple[bool, dict[str, Any]]:
    """Optionally call Gemini 2.5 Flash for a pulp Chronicle Zine recap, else return copy_prompt."""
    prompt = build_chronicle_recap_prompt(character, chronicle)
    resolved_key = _resolve_google_api_key(api_key)

    if not resolved_key:
        return False, {
            "mode": "copy_prompt",
            "detail": (
                "GOOGLE_API_KEY is not configured. Copy the chronicle prompt below into your "
                "preferred AI tool to generate a vintage 1978 paperback recap."
            ),
            "prompt": prompt,
        }

    try:
        from google import genai

        client = genai.Client(api_key=resolved_key)
        response = await client.aio.models.generate_content(
            model=GEMINI_TEXT_MODEL,
            contents=[prompt],
        )
        text = (getattr(response, "text", None) or "").strip()
        if not text:
            return False, {
                "mode": "copy_prompt",
                "detail": "Gemini API returned an empty response. Use Copy Prompt mode instead.",
                "prompt": prompt,
            }
        return True, {
            "mode": "gemini_api",
            "model": GEMINI_TEXT_MODEL,
            "recap": text,
        }
    except Exception as exc:
        return False, {
            "mode": "copy_prompt",
            "detail": f"Gemini API call failed ({type(exc).__name__}). Use Copy Prompt mode instead.",
            "prompt": prompt,
        }
