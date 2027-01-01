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


async def generate_backstory_byok(
    character: CharacterSheet,
    world_backstory: str = "",
    api_key: str | None = None,
) -> tuple[bool, dict[str, Any]]:
    """Optionally call Gemini 2.5 Flash if GOOGLE_API_KEY is configured, else return copy_prompt payload."""
    prompt = build_backstory_prompt(character, world_backstory=world_backstory)
    resolved_key = api_key if api_key is not None else os.environ.get("GOOGLE_API_KEY")
    if not resolved_key:
        load_dotenv(override=False)
        resolved_key = os.environ.get("GOOGLE_API_KEY")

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
