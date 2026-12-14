"""1978 Gamma World 1st Edition Tabletop Referee Screen & Campaign Prep Engine.

Pure Python rules and generator module (no FastAPI imports, no mutable globals).
All randomized functions accept an injectable ``rng: random.Random | None = None``
for deterministic automated testing and reproducible Referee prep seeds.
"""

from __future__ import annotations

import copy
import random
from typing import Any

from app.engine.artifacts import (
    build_mystery_artifact_prompt,
    roll_random_artifact,
    roll_salvage,
)
from app.engine.characters import Attributes, CharacterType, compute_derived_modifiers
from app.engine.data_store import GameData
from app.engine.dice import roll_dice, roll_individual
from app.engine.encounters import (
    TERRAIN_LABELS,
    roll_reaction,
    roll_terrain_encounter,
)
from app.engine.experience import get_artifact_identification_xp
from app.engine.matrices import resolve_poison, resolve_radiation

DEFAULT_ROBOT_IMAGE_URL = "/assets/images/ui/web/workshop-hero.webp"

_ROBOT_CATEGORY_IMAGES: dict[str, str] = {
    "security": "/assets/images/robots/companion-security.webp",
    "military": "/assets/images/robots/companion-security.webp",
    "borg": "/assets/images/robots/companion-security.webp",
    "medical": "/assets/images/robots/companion-medical-recon.webp",
    "ecology": "/assets/images/robots/companion-medical-recon.webp",
    "cargo": "/assets/images/robots/companion-utility.webp",
    "engineering": "/assets/images/robots/companion-utility.webp",
    "robotoid": "/assets/images/robots/companion-utility.webp",
}

_OPEN_TERRAINS: frozenset[str] = frozenset(
    {"clear", "desert", "water_areas", "radioactive_zones"}
)

_LOCATION_KINDS: tuple[str, ...] = (
    "village",
    "tribe",
    "band",
    "river_city",
    "mech_land",
    "ancient_building",
    "fortification",
    "spaceport",
)

_LOCATION_KIND_LABELS: dict[str, str] = {
    "village": "Wasteland Village",
    "tribe": "Semi-Nomadic Tribe",
    "band": "Nomadic Band",
    "river_city": "River / Coastal City",
    "mech_land": "Mech-Land (Robot Farm)",
    "ancient_building": "Ancient Building",
    "fortification": "Ancient Fortification",
    "spaceport": "Ruined Spaceport",
}

_FORTIFICATION_STATES: tuple[tuple[str, str], ...] = (
    (
        "Depowered",
        "Primary reactors have gone dark; security grids are offline and upper levels show signs of past scavenging.",
    ),
    (
        "Active",
        "Automated security grids, sensors, and robotic patrols remain powered on pre-Collapse programming without human direction.",
    ),
    (
        "Manned",
        "Active installation occupied and directed by an organized intelligence; vaults and machinery remain well-preserved.",
    ),
)

_LOCATION_NAME_PARTS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "village": (
        ("Ash", "Bramble", "Cinder", "Iron", "Moss", "Ochre", "Red", "Rust", "Thorn", "Willow"),
        ("brook", "crossing", "ford", "haven", "hollow", "mire", "post", "ridge", "stead", "well"),
    ),
    "tribe": (
        ("Broken-Spear", "Cinder-Wolf", "Glass-Sky", "Green-Antler", "Iron-Root", "Red-Crater", "Star-Fall", "Storm-Mane"),
        ("Clan", "Folk", "Kin", "Nation", "Runners", "Speakers"),
    ),
    "band": (
        ("Ash", "Blight", "Dust", "Flint", "Gravel", "Outrider", "Rift", "Scorch"),
        ("Drifters", "Foragers", "Prowlers", "Raiders", "Rovers", "Scouts"),
    ),
    "river_city": (
        ("Bridge", "Delta", "Ferry", "Highwater", "Lock", "Pier", "Silt", "Turbine"),
        ("gate", "haven", "market", "port", "reach", "spire", "town", "watch"),
    ),
    "mech_land": (
        ("Agri-Grid", "Bio-Terrace", "Canning Sector", "Grain Vault", "Harvest Matrix", "Hydro-Tract"),
        ("Alpha-4", "Beta-9", "Delta-7", "Gamma-12", "Omega-3", "Sector-6"),
    ),
    "ancient_building": (
        ("Archive Annex", "Cryo-Lab", "Civic Directorate", "Defense Depot", "Research Spire", "Seismic Vault"),
        ("Block 14", "Complex 9", "Facility 22", "Hall C", "Sector 5", "Wing 8"),
    ),
    "fortification": (
        ("Bastion", "Bunker", "Citadel", "Command Silo", "Garrison", "Redoubt"),
        ("Aegis-3", "Blackrock-7", "Ironwall-11", "Kilo-4", "Sentinel-9", "Vanguard-6"),
    ),
    "spaceport": (
        ("Apollo-7", "Centauri", "Helios", "Orbital Apron", "Starfield", "Valkyrie-9"),
        ("Launch Basin", "Port Authority", "Shuttle Field", "Starport", "Terminal", "Transfer Pad"),
    ),
}

_LOCATION_ALLIANCE_PREFS: dict[str, tuple[str, ...]] = {
    "village": ("brotherhood-of-thought", "seekers", "restorationists", "healers", "the-iron-society"),
    "tribe": ("seekers", "the-iron-society", "zoopremisists", "brotherhood-of-thought", "the-ranks-of-the-fit"),
    "band": ("friends-of-entropy", "knights-of-genetic-purity", "the-iron-society", "seekers", "the-radioactivists"),
    "river_city": ("seekers", "the-ranks-of-the-fit", "restorationists", "brotherhood-of-thought", "the-created"),
    "mech_land": ("the-followers-of-the-voice", "restorationists", "the-ranks-of-the-fit", "seekers", "the-created"),
    "ancient_building": ("restorationists", "the-archivists", "the-followers-of-the-voice", "the-created", "the-iron-society"),
    "fortification": ("restorationists", "the-ranks-of-the-fit", "the-followers-of-the-voice", "the-created", "knights-of-genetic-purity"),
    "spaceport": ("the-radioactivists", "restorationists", "the-followers-of-the-voice", "the-archivists", "the-created"),
}

_LOCATION_READ_ALOUDS: dict[str, tuple[str, ...]] = {
    "village": (
        "Weathered timber palisades ring clusters of mud-and-sheet-metal huts beneath a pall of cookfire smoke. "
        "Sentries clutching heavy crossbows watch the approach from tilted duralloy signposts while mutant pack-beasts snort in the pens.",
        "Tucked beside a cracked culvert, this settlement hums with cautious trade and hammering scrap-iron. "
        "Painted bone charms dangle above the gate, and every stranger's satchel draws narrowed, suspicious glances.",
    ),
    "tribe": (
        "Hide pavilions and woven reed shelters stretch across the ridge, ringed by painted totems fashioned from polished Ancient hubcaps. "
        "Storytellers chant beside low ember pits while scouts in bone-plate armor test the wind.",
        "A sprawling semi-nomadic encampment occupies the sheltered basin, its banners stitched from faded hazard-cloth and cured hides. "
        "Drums beat a measured warning cadence as warriors step forward to take the measure of newcomers.",
    ),
    "band": (
        "Lean-to tarps and ash-ringed firepits mark a camp ready to vanish at a moment's notice. "
        "Hard-eyed outriders keep spears and slings close at hand, their pack-frames lashed tight with salvaged wire and dried rations.",
        "No walls guard this roving encampment, only sharp-eyed lookouts perched atop rusted chassis hulks. "
        "Every third figure carries notched blades or battered hunting bows, watching the horizon as closely as the party.",
    ),
    "river_city": (
        "Terraced markets of salvaged brick and riveted hull-plate climb from the muddy riverfront, crowded with Pure Strain Humans, "
        "mutated humanoids, furry beast-folk, and silent mobile plants haggling beneath patched awnings. "
        "Barges laden with sealed metal food-tins pole through the locks under watchful banner-guards.",
        "Smoke curls from foundry chimneys built into the piers of a shattered pre-Collapse suspension bridge. "
        "The roar of crowded bazaar alleys blends with distant clanking from automated agricultural tracks beyond the outer wall.",
    ),
    "mech_land": (
        "Arrow-straight furrows of unnaturally uniform crops roll toward a windowless concrete silos-block humming with buried generators. "
        "Polished wheeled and hovering metal shells glide between the rows, harvesting and sealing gleaming ration tins in eerie silence.",
        "Chain-link remnants and glowing amber perimeter pylons divide wild mutant brush from manicured hydroponic terraces. "
        "A low mechanical thrumming vibrates through your boots as tracked maintenance units pause and pivot optical lenses toward the treeline.",
    ),
    "ancient_building": (
        "A monolith of earthquake-proof ferro-concrete rises out of tangled vines, its tinted blast-glass cracked but stubbornly intact. "
        "Faint ozone drifts from a recessed airlock door etched with color-coded stripes and unreadable Ancient numerals.",
        "Half-buried beneath centuries of windblown grit, the armored facade still bears faded insignia of a forgotten pre-Collapse directorate. "
        "Through a buckled maintenance hatch, stale chilled air escapes alongside the rhythmic blink of a solitary amber status lamp.",
    ),
    "fortification": (
        "Sloped duralloy blast-doors and sunken sensor cupolas guard a hardened bunker carved straight into the bedrock. "
        "Scorched craters and rusted war-wreckage litter the outer kill-zone, warning that whatever sleeps inside was built to outlast the Apocalypse.",
        "Massive reinforced concrete ribs jut from the hillside like the spine of a buried leviathan. "
        "A stenciled clearance seal flakes above the main iris valve, and the wind hums eerily across silent turret housings.",
    ),
    "spaceport": (
        "Glassed blast-aprons stretch for kilometers across a cratered plain where the sky shimmers with dry static heat. "
        "Shattered gantry towers lean like ribs around half-collapsed ferro-concrete hangars big enough to swallow a whole village.",
        "Crazed ceramic tiles crunch underfoot along a vast, scorched tarmac split by vitrified impact craters. "
        "Far across the apron, the armored curve of an intact launch bunker gleams under the dust, flanked by toppled fueling pylons.",
    ),
}

_LEADER_TITLES: dict[str, tuple[str, ...]] = {
    "village": ("Village Shaman", "Elder Chief", "Gate-Warden", "Relic-Keeper"),
    "tribe": ("War Chief", "Peace Chief", "Lore-Speaker", "Clan Matriarch"),
    "band": ("Outrider Captain", "Trail Boss", "Scout-Chief", "Pack-Leader"),
    "river_city": ("Harbor Factor", "Council Magistrate", "Guild Marshal", "Lock-Warden"),
    "mech_land": ("Overseer Factor", "Supervisory Borg Unit", "Harvest Steward", "Shrine Tech-Priest"),
    "ancient_building": ("Expedition Director", "Archive Warden", "Custodian Android", "Complex Overseer"),
    "fortification": ("Bunker Commander", "Garrison Prefect", "Supervisory Borg", "Vault Strategist"),
    "spaceport": ("High Pilgrim", "Apron Commandant", "Flight-Deck Custodian", "Hangar Overseer"),
}

_STAGE_ID_FALLBACK: dict[int, str] = {
    1: "Stage I — Ordinary citizens (Brown or Yellow)",
    2: "Stage II — Civil service / military / emergency (Blue or Red/White)",
    3: "Stage III — Scientific and medical (Gray, Green, or White)",
    4: "Stage IV — Law enforcement (Red)",
    5: "Stage V — Military command and civil authorities (Red and Blue)",
}

_CURIOSITY_FINDS: tuple[str, ...] = (
    "Sealed tin of pre-Collapse Mech-Land protein stew (edible, 15 Domars)",
    "Pouch of 12 intact glass marbles and brass buttons (tribal barter goods)",
    "Cracked plastic Stage I.D. badge with faded color stripe",
    "Coil of 20 meters of braided duralloy micro-wire (impossible to snap by hand)",
    "Watertight aluminum map-tube holding a yellowed highway chart fragment",
    "Bundle of 3 dry chemical flare-sticks that still smell sharply of sulfur",
    "Polished mirror-alloy compact coveted by wasteland traders",
    "Stamped steel canteen etched with pre-Collapse garrison numerals",
    "Velvet-lined case holding 4 crystalline lenses from an Ancient optic sight",
    "Jar of preserved antiseptic salve marked with a faded red cross",
    "Tarnished silver locket containing a tiny holographic portrait",
    "Box of 10 intact crossbow bolts tipped with salvaged duralloy scraps",
)

_HOARD_TIER_CONFIG: dict[str, dict[str, Any]] = {
    "scavenger_pack": {
        "label": "Scavenger Pack",
        "domar_dice": (3, 10, 5),
        "gold_dice": (1, 4),
        "curiosity_range": (1, 2),
        "artifact_counts": (0, 1, 1),
        "categories": (
            "misc_energy_devices",
            "medical_equipment",
            "grenades",
            "pistols",
            "energy_weapons",
        ),
    },
    "ruin_locker": {
        "label": "Ruin Locker",
        "domar_dice": (5, 10, 10),
        "gold_dice": (2, 6),
        "curiosity_range": (2, 2),
        "artifact_counts": (1, 1, 2),
        "categories": (
            "pistols",
            "energy_weapons",
            "grenades",
            "misc_energy_devices",
            "medical_equipment",
            "armor",
        ),
    },
    "military_armory": {
        "label": "Military Armory",
        "domar_dice": (6, 10, 15),
        "gold_dice": (3, 6),
        "curiosity_range": (2, 3),
        "artifact_counts": (2, 2, 3),
        "categories": (
            "pistols",
            "rifles",
            "energy_weapons",
            "grenades",
            "bombs_and_missiles",
            "armor",
        ),
    },
    "vault_hoard": {
        "label": "Ancient Vault Hoard",
        "domar_dice": (10, 10, 20),
        "gold_dice": (5, 10),
        "curiosity_range": (3, 4),
        "artifact_counts": (2, 3, 3),
        "categories": (
            "pistols",
            "rifles",
            "energy_weapons",
            "grenades",
            "bombs_and_missiles",
            "armor",
            "misc_energy_devices",
            "medical_equipment",
            "vehicles",
            "robotic_units",
        ),
    },
}

# Strictly spoiler-free 2471 tribal sensory templates (no modern item names or tech giveaways).
_OFFLINE_CATEGORY_SILHOUETTES: dict[str, tuple[str, ...]] = {
    "pistols": (
        "a palm-sized L-shaped ingot of matte dark metal with a smooth grip and a narrow circular aperture at its snout",
        "a heavy, one-handed alloy tube balanced over a contoured handle, fitted with a recessed finger-loop and tiny sighting bead",
        "a compact, seamless metallic wand angled like a bent branch, surprisingly dense in the palm with a dark glass eye at the tip",
    ),
    "rifles": (
        "a long, two-handed rod of brushed pale alloy with a shoulder rest, cooling fins along the shaft, and a hooded tube up front",
        "an elongated dark cylinder mounted to a sculpted grip-frame, bearing twin raised notch-sights and a smooth forward barrel",
        "a stiff yard-long staff of ribbed composite metal with a broad butt-plate and a thick mirrored throat at the far end",
    ),
    "energy_weapons": (
        "a sleek, wrist-length haft of insulated dark metal crowned by a humming metallic prong or dull grey edge",
        "a balanced close-quarters handle wrapped in ribbed rubbery grip-bands, ending in a rigid metal spine with tiny recessed vents",
        "a coiled braided-metal rod attached to a heavy grip-pommel with an unmarked collar ring",
    ),
    "grenades": (
        "a dense, fist-sized metal ovoid ringed with shallow grooves and capped by a stubborn pull-ring and thumb-lever",
        "a squat palm-fitting canister painted in faded hazard stripes with a recessed stud set flush into its top rim",
        "a cold, surprisingly heavy metallic sphere notched like a pinecone, sporting a tiny brass pin through its neck",
    ),
    "bombs_and_missiles": (
        "a bulky, matte-finished metal casing with folded tail-fins and worn crimson chevrons stenciled across its flanks",
        "a heavy sealed drum of hardened grey alloy fitted with recessed lifting lugs and a locked inset panel",
        "a smooth, shoulder-heavy metallic cylinder tapering to a ceramic nose-cone banded with faded yellow markings",
    ),
    "armor": (
        "interlocking shells of rigid, feather-light ceramic and grey weave tailored to wrap a torso and limbs with clicking clasps",
        "a stiff, articulated harness of dull enameled plates joined by flexible dark fabric and sealed collar-rings",
        "molded body-plates of pale composite metal lined with dusty foam padding and strange magnetic buckles",
    ),
    "vehicles": (
        "an enclosed, streamlined metal carriage resting on weathered skirts or flattened black rings, complete with clear view-canopy and padded seats",
        "a broad, low-slung hull of battered duralloy big enough to seat several travelers behind a curved dashboard of dark glass",
        "a dusty pre-Collapse wheeled or hovering chariot with sealed cowlings and an intact steering yoke inside the cabin",
    ),
    "misc_energy_devices": (
        "a palm-to-pack-sized box of smooth slate alloy fitted with braided leads, clear inset lenses, and crisp recessed seams",
        "an enigmatic pre-Collapse instrument housing made of cool satin metal, humming faintly when turned toward the light",
        "a sealed hand-tool of dense matte polymer and polished steel with folded clasps and tiny unmarked sockets",
    ),
    "robotic_units": (
        "a dusty, jointed metallic figure or rolling drum-chassis crowned with dark glass sensor domes and folded manipulator arms",
        "a silent mechanical construct of riveted enamel plating, its limp articulated limbs coiled beside a sealed chest-plate",
        "an upright or tracked shell of weathered Ancient steel studded with unlit optical lenses and recessed access panels",
    ),
    "medical_equipment": (
        "a clean, ivory-white casing or crystal-clear ampoule marked with a faded crimson emblem and sealed with silver foil",
        "a smooth, pale clinical canister or spring-loaded needle tube smelling faintly of sharp, unfamiliar spirits",
        "an immaculate pale-enameled shell or glassy vial resting in molded foam, bearing neat rows of tiny Ancient numerals",
    ),
}

_OFFLINE_CONDITION_SENSORY: dict[str, str] = {
    "Obviously Broken": (
        "Its outer shell is split open and scorched; loose fragments rattle inside whenever it shifts, "
        "and a sour whiff of burnt dust clings to its cracked seams."
    ),
    "Poor": (
        "Thick rust-crust and centuries of ruin-grime cake its joints; its switches resist the thumb "
        "and any clear surfaces have gone milky and scratched."
    ),
    "Fair": (
        "Scuffed and pitted from generations in the rubble, it still feels solid in the hand, "
        "with most seals holding fast despite dulled paint."
    ),
    "Good": (
        "Beneath a dry blanket of grey dust, the casing remains clean and tight, "
        "with crisp faded markings and hinges that move smoothly."
    ),
    "Excellent": (
        "Remarkably well preserved, its satin alloy surface catches the light cleanly "
        "and every seam sits flush with barely a hairline scratch."
    ),
    "Perfect": (
        "Uncannily spotless—as though sealed away an hour before the sky burned—its finish gleams "
        "cold and untouched, carrying a faint, dry stillness."
    ),
}

_OFFLINE_CHART_CONTROLS: dict[str, str] = {
    "A": "Only two or three simple raised studs and a recessed latch break its surface, almost begging for an inquisitive thumb.",
    "B": "A tight cluster of numbered dials, sliding toggles, and tiny dark jewel-windows lines one side, waiting to be tested.",
    "C": "An intricate mosaic of glassy view-plates, hair-fine symbols, and multi-stage switches confronts anyone daring enough to touch it.",
}

_NPC_FIRST_NAMES: tuple[str, ...] = (
    "Bram", "Cora", "Dax", "Elda", "Fenn", "Garr", "Hesta", "Ivor",
    "Jael", "Kael", "Lira", "Marek", "Nyx", "Orin", "Pell", "Renn",
    "Sable", "Tarn", "Uruk", "Vara", "Wren", "Yara", "Zane", "Kira",
)

_NPC_EPITHETS: tuple[str, ...] = (
    "of Ashbrook", "Iron-Jaw", "the Rustwalker", "Red-Mane", "of Deadwater",
    "Scrap-Finder", "Long-Stride", "Glass-Eye", "of Cinderford", "Thornback",
    "Quiet-Step", "of the Sunken Road", "Dust-cloak", "Star-Watcher", "Flint-Hand",
)

_NPC_MUTATED_ANIMALS: tuple[str, ...] = (
    "Mutated Badger",
    "Mutated Gray Wolf",
    "Mutated Black Bear",
    "Mutated Red-Tailed Hawk",
    "Mutated Raccoon",
    "Mutated Monitor Lizard",
    "Mutated Mountain Lynx",
    "Mutated Wild Boar",
    "Mutated River Otter",
    "Mutated Raven",
    "Mutated Coyote",
    "Mutated Stag",
)

_NPC_ROLES: tuple[str, ...] = (
    "Caravan Guide",
    "Ruins Broker",
    "Tribal Shaman",
    "Mercenary Scout",
    "Wandering Medic",
    "Relic Fence",
    "Border Warden",
    "Alliance Envoy",
    "Salvage Diver",
    "Trail Hunter",
)

_NPC_MOTIVATIONS: tuple[str, ...] = (
    "Seeking a Stage III+ I.D. card to unlock a sealed bunker two days east.",
    "Collecting intact pre-Collapse ration tins to buy safe winter passage for their kin.",
    "Hunting a rogue security robot that wiped out their previous salvage crew.",
    "Quietly mapping hidden Cryptic Alliance drop-points for a rival patron.",
    "Searching for a working Medi-Kit or Rejuv-Chamber to cure a dying clan elder.",
    "Trying to offload a glowing Ancient cylinder before the wrong faction notices it.",
    "Escorting a sealed message-tube to the nearest River City council.",
    "Looking for dependable blades to scout a newly exposed highway tunnel.",
)

_NPC_RUMORS: tuple[str, ...] = (
    "Three watches north, a Mech-Land silo opened its outer gate on its own and began broadcasting old voices.",
    "A patrol wearing bright red squares was spotted interrogating scavengers along the duralloy overpass.",
    "Someone pulled an unmarked ceramic chest from the glass crater—and everyone who touched it grew feverish by dusk.",
    "The Archivists are paying triple Domars for any working metal voice-box, no questions asked.",
    "Two Defense/Attack Borgs woke up near the old launch apron after a lightning storm cracked the perimeter fence.",
    "A lone Healer passed through yesterday warning of a creeping poison-vine bloom choking the eastern ford.",
    "Rumors say a hidden Think Tank beneath the ruined civic archive still answers questions if you speak with a Stage IV badge.",
    "A mutant caravan vanished near the salt flats—their pack-beasts wandered back untouched, carrying empty collars.",
)

_NPC_WEAPONS: tuple[dict[str, Any], ...] = (
    {"name": "Spear", "weapon_class": 1, "damage_dice": "1d6", "range_m": 20},
    {"name": "Short Sword", "weapon_class": 3, "damage_dice": "1d6", "range_m": None},
    {"name": "Long Sword", "weapon_class": 3, "damage_dice": "1d8", "range_m": None},
    {"name": "Battle Axe", "weapon_class": 2, "damage_dice": "1d8", "range_m": None},
    {"name": "Crossbow (15 Bolts)", "weapon_class": 9, "damage_dice": "1d4", "range_m": 120},
    {"name": "Bow (15 Arrows)", "weapon_class": 9, "damage_dice": "1d6", "range_m": 100},
    {"name": "Mace", "weapon_class": 1, "damage_dice": "1d6+1", "range_m": None},
    {"name": "Slug Thrower", "weapon_class": 10, "damage_dice": "2d6", "range_m": 30},
    {"name": "Vibro Dagger", "weapon_class": 4, "damage_dice": "2d6", "range_m": None},
)

_NPC_ARMORS: tuple[dict[str, Any], ...] = (
    {"name": "Furs or Skins", "base_ac": 8},
    {"name": "Cured Hide / Plant Fiber Armor", "base_ac": 6},
    {"name": "Sheath / Piece Metal Armor", "base_ac": 4},
    {"name": "No Armor", "base_ac": 10},
)

_NPC_ALLIANCE_POOLS: dict[str, tuple[str, ...]] = {
    "psh": (
        "brotherhood-of-thought",
        "seekers",
        "knights-of-genetic-purity",
        "healers",
        "restorationists",
        "the-followers-of-the-voice",
        "friends-of-entropy",
    ),
    "humanoid": (
        "brotherhood-of-thought",
        "seekers",
        "the-iron-society",
        "healers",
        "restorationists",
        "the-followers-of-the-voice",
        "the-archivists",
        "the-radioactivists",
        "friends-of-entropy",
    ),
    "mutated_animal": (
        "brotherhood-of-thought",
        "zoopremisists",
        "the-ranks-of-the-fit",
        "healers",
        "the-followers-of-the-voice",
        "the-radioactivists",
        "friends-of-entropy",
    ),
}

_ARCHETYPE_ALIASES: dict[str, str] = {
    "random": "random",
    "psh": "psh",
    "pure strain human": "psh",
    "pure_strain_human": "psh",
    "human": "psh",
    "humanoid": "humanoid",
    "mutated human": "humanoid",
    "mutated_animal": "mutated_animal",
    "mutated animal": "mutated_animal",
    "animal": "mutated_animal",
}


def _resolve_rng(rng: random.Random | None) -> random.Random:
    return rng if rng is not None else random.Random()


def _demeanor_from_reaction_roll(clamped_roll: int) -> str:
    if clamped_roll <= 2:
        return "Extremely Hostile (Immediate Attack)"
    if clamped_roll <= 5:
        return "Hostile / Distrustful"
    if clamped_roll <= 8:
        return "Uncertain / Cautious"
    if clamped_roll <= 11:
        return "Friendly / Willing to Parley"
    return "Enthusiastic / Loyal"


def _robot_image_for_category(category: str) -> str:
    key = category.strip().lower()
    return _ROBOT_CATEGORY_IMAGES.get(key, DEFAULT_ROBOT_IMAGE_URL)


def _stage_id_label(game_data: GameData, stage: int) -> str:
    clamped = max(1, min(5, int(stage)))
    if isinstance(game_data.robots, dict):
        sec = game_data.robots.get("security_id_stages", {})
        for row in sec.get("stages", []):
            if int(row.get("stage", 0)) == clamped:
                roman = row.get("roman", str(clamped))
                auth = row.get("authority", "")
                return f"Stage {roman} — {auth}"
    return _STAGE_ID_FALLBACK[clamped]


def _get_defense_borg_stats(game_data: GameData) -> dict[str, Any]:
    if isinstance(game_data.robots, dict):
        for arch in game_data.robots.get("archetypes", []):
            if arch.get("id") == "defense-attack-borg":
                return dict(arch)
    return {
        "id": "defense-attack-borg",
        "name": "Defense/Attack Borg",
        "armor_class": 1,
        "hit_points": 200,
        "energy_screen_hp": 100,
        "control": "Self-controlled, Stage V I.D., special electronic",
        "movement": "Anti-grav pods 96 KPH",
    }


def build_offline_artifact_read_aloud(
    item: dict[str, Any],
    condition: dict[str, Any] | str | None,
    rng: random.Random | None = None,
) -> str:
    """Build a deterministic, spoiler-free 2471 sensory description for tabletop players.

    Never reveals the artifact's modern catalog name or technical function.
    """
    generator = _resolve_rng(rng)
    category = str(item.get("category") or "misc_energy_devices").strip().lower()
    chart = str(item.get("chart") or "A").strip().upper()
    cond_label = (
        str(condition.get("condition") or "Fair")
        if isinstance(condition, dict)
        else str(condition or "Fair")
    )

    silhouettes = _OFFLINE_CATEGORY_SILHOUETTES.get(
        category,
        _OFFLINE_CATEGORY_SILHOUETTES["misc_energy_devices"],
    )
    silhouette = generator.choice(silhouettes)
    wear_text = _OFFLINE_CONDITION_SENSORY.get(
        cond_label,
        _OFFLINE_CONDITION_SENSORY["Fair"],
    )
    controls_text = _OFFLINE_CHART_CONTROLS.get(chart, _OFFLINE_CHART_CONTROLS["A"])

    extra_detail = ""
    power_source = str(item.get("power_source") or "").strip().lower()
    if power_source and power_source not in ("none", "n/a", "unpowered"):
        extra_detail = " A recessed hatch near the base looks shaped to accept an Ancient power cell."

    return f"You uncover {silhouette}. {wear_text} {controls_text}{extra_detail}"


def get_full_reference_matrices(game_data: GameData) -> dict[str, Any]:
    """Return complete 1978 Gamma World lookup tables for an interactive Referee Screen."""
    if not isinstance(game_data.matrices, dict):
        raise ValueError("Matrices dataset is not loaded")

    matrices = game_data.matrices
    weapon_classes = [dict(wc) for wc in matrices.get("weapon_classes", [])]
    armor_classes = [dict(ac) for ac in matrices.get("armor_classes", [])]
    wc_desc_map = {int(wc["class"]): str(wc.get("description", "")) for wc in weapon_classes}

    m1_raw = matrices["physical_attack_matrix_1"]
    m1_grid = copy.deepcopy(m1_raw["by_weapon_class"])
    ac_cols = list(range(1, 11))
    m1_rows = [
        {
            "weapon_class": wc,
            "description": wc_desc_map.get(wc, ""),
            "cells": dict(m1_grid[str(wc)]),
            "values": [m1_grid[str(wc)][str(ac)] for ac in ac_cols],
        }
        for wc in range(1, 17)
        if str(wc) in m1_grid
    ]

    m2_raw = matrices["physical_attack_matrix_2"]
    m2_brackets = list(m2_raw.get("brackets", []))
    m2_grid = copy.deepcopy(m2_raw["by_hit_dice"])
    m2_rows = [
        {
            "bracket": bracket,
            "cells": dict(m2_grid[bracket]),
            "values": [m2_grid[bracket][str(ac)] for ac in ac_cols],
        }
        for bracket in m2_brackets
        if bracket in m2_grid
    ]

    mental_raw = matrices["mental_attack_matrix"]
    ms_scores = list(range(3, 19))
    mental_grid = copy.deepcopy(mental_raw["by_attacker_ms"])
    mental_rows = [
        {
            "attacker_ms": ms,
            "cells": dict(mental_grid[str(ms)]),
            "values": [mental_grid[str(ms)][str(def_ms)] for def_ms in ms_scores],
        }
        for ms in ms_scores
        if str(ms) in mental_grid
    ]

    poison_raw = matrices["poison_matrix"]
    hazard_scores = list(range(3, 19))
    poison_grid = copy.deepcopy(poison_raw["by_intensity"])
    poison_rows = [
        {
            "intensity": intensity,
            "cells": dict(poison_grid[str(intensity)]),
            "values": [poison_grid[str(intensity)][str(cn)] for cn in hazard_scores],
        }
        for intensity in hazard_scores
        if str(intensity) in poison_grid
    ]

    rad_raw = matrices["radiation_matrix"]
    rad_grid = copy.deepcopy(rad_raw["by_intensity"])
    rad_rows = [
        {
            "intensity": intensity,
            "cells": dict(rad_grid[str(intensity)]),
            "values": [rad_grid[str(intensity)][str(cn)] for cn in hazard_scores],
        }
        for intensity in hazard_scores
        if str(intensity) in rad_grid
    ]

    attr_mods = copy.deepcopy(matrices.get("attribute_modifiers", {}))
    charisma_data = attr_mods.get("charisma", {})

    security_id_stages = (
        copy.deepcopy(game_data.robots.get("security_id_stages", {}))
        if isinstance(game_data.robots, dict)
        else {}
    )
    condition_table = (
        copy.deepcopy(game_data.artifacts.get("condition_table", []))
        if isinstance(game_data.artifacts, dict)
        else []
    )

    quick_reference: dict[str, Any] = {
        "movement": {
            "melee_turn_seconds": 10,
            "standard_human_rate": "12m per melee turn (normal); 24m/turn running",
            "kph_conversion_rule": "Meters per 10-second melee turn = KPH x 2.8 (1978 p.39).",
            "overland_terrain": [
                {"terrain": "Duralloy Highway", "rate": "1.5x overland (full vehicle speed)"},
                {"terrain": "Clear / Plains", "rate": "Normal (1.0x)"},
                {"terrain": "Forest / Hills / Desert", "rate": "2/3 normal speed"},
                {"terrain": "Mountains / Ruins / Swamp", "rate": "1/2 normal speed"},
            ],
            "surprise_rule": "Roll 1d6 per side; 1-2 indicates surprised (forfeits 1 melee turn).",
            "encounter_distance": "Open wilderness: 4d6 x 10m; Dense/Ruins: 2d6 x 10m; Indoors: 1d6 x 5m.",
        },
        "watches_and_time": {
            "watches_per_day": 4,
            "watch_schedule": ["Dawn (6h)", "Day (6h)", "Dusk (6h)", "Night (6h)"],
            "rest_healing": "1 full day of rest restores 1d6 HP (1978 p.21); Medi-Kit restores 3d6 HP.",
            "radiation_mutation_delay": "Radiation 'M' manifests as a random mutation in 1 week (7 days).",
            "poison_antidote_window": "Specific intensity antidote within 2 melee rounds converts 'D' to 2d6 HP.",
            "cryptic_alliance_daily_check": "75% chance per day within an Alliance's active map radius.",
        },
        "encumbrance": {
            "unit": "kilograms (kg)",
            "bands": [
                {"band": "Light", "load": "0-20 kg", "movement": "Full (12m/turn)", "note": "No travel penalty."},
                {"band": "Moderate", "load": "21-40 kg", "movement": "3/4 (9m/turn)", "note": "Faster fatigue on forced marches."},
                {"band": "Heavy", "load": "41-60 kg", "movement": "1/2 (6m/turn)", "note": "Cannot sprint or evade cleanly."},
                {"band": "Overloaded", "load": ">60 kg (or PS x 5 kg)", "movement": "1/4 (3m/turn)", "note": "Requires PS check for strenuous action."},
            ],
        },
        "morale": {
            "check_die": "2d6 (roll <= morale rating to hold; apply leader CH morale & cross-type mods)",
            "triggers": [
                "First ally falls or suffers massive Ancient energy-weapon damage",
                "Force reduced to 50% of starting numbers",
                "Leader slain, incapacitated, or retreats",
                "Confronted with unfamiliar overwhelming technology or psionics",
            ],
            "fearless_exceptions": "Androids, Programmed/Wild Robots, and mindless mutated plants never check morale.",
        },
        "security_id_stages": security_id_stages,
        "artifact_condition_table": condition_table,
    }

    return {
        "source": str(matrices.get("source", "")),
        "weapon_classes": weapon_classes,
        "armor_classes": armor_classes,
        "weapons_damage_table": copy.deepcopy(matrices.get("weapons_damage_table", [])),
        "fatigue_factors": copy.deepcopy(matrices.get("fatigue_factors", {})),
        "physical_attack_matrix_1": {
            "die": str(m1_raw.get("die", "1d20")),
            "notes": str(m1_raw.get("notes", "")),
            "col_headers": ac_cols,
            "by_weapon_class": m1_grid,
            "rows": m1_rows,
        },
        "physical_attack_matrix_2": {
            "die": str(m2_raw.get("die", "1d20")),
            "notes": str(m2_raw.get("notes", "")),
            "brackets": m2_brackets,
            "col_headers": ac_cols,
            "by_hit_dice": m2_grid,
            "rows": m2_rows,
        },
        "mental_attack_matrix": {
            "die": str(mental_raw.get("die", "1d20")),
            "legend": copy.deepcopy(mental_raw.get("legend", {})),
            "advancement_rule": str(mental_raw.get("advancement_rule", "")),
            "scores": ms_scores,
            "by_attacker_ms": mental_grid,
            "rows": mental_rows,
        },
        "poison_matrix": {
            "legend": copy.deepcopy(poison_raw.get("legend", {})),
            "antidote_rule": str(poison_raw.get("antidote_rule", "")),
            "notes": str(poison_raw.get("notes", "")),
            "intensities": hazard_scores,
            "constitutions": hazard_scores,
            "by_intensity": poison_grid,
            "rows": poison_rows,
        },
        "radiation_matrix": {
            "legend": copy.deepcopy(rad_raw.get("legend", {})),
            "notes": str(rad_raw.get("notes", "")),
            "intensities": hazard_scores,
            "constitutions": hazard_scores,
            "by_intensity": rad_grid,
            "rows": rad_rows,
        },
        "attribute_modifiers": attr_mods,
        "cross_type_charisma": {
            "psh_bonus": str(charisma_data.get("psh_bonus", "")),
            "columns": ["Followers Mod", "Morale Mod", "Reaction Mod"],
            "cross_type_modifiers": copy.deepcopy(charisma_data.get("cross_type_modifiers", {})),
            "charisma_table": copy.deepcopy(charisma_data.get("table", {})),
            "reaction_table_2d6": copy.deepcopy(charisma_data.get("reaction_table_2d6", [])),
        },
        "quick_reference": quick_reference,
    }


def generate_encounter_card(
    game_data: GameData,
    terrain: str,
    party_size: int = 4,
    include_salvage: bool = True,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Roll a complete, ready-to-run tabletop encounter card with HP checkboxes & salvage."""
    if not isinstance(party_size, int) or isinstance(party_size, bool) or not (1 <= party_size <= 20):
        raise ValueError(f"party_size must be an integer between 1 and 20, got {party_size!r}")

    generator = _resolve_rng(rng)
    raw = roll_terrain_encounter(game_data, terrain=terrain, rng=generator)
    terrain_key = str(raw["terrain"])
    enc_type = str(raw["encounter_type"])

    # Starting distance (4d6 x 10m open, 2d6 x 10m dense/ruins)
    if terrain_key in _OPEN_TERRAINS:
        dist_rolls = roll_individual(4, 6, rng=generator)
        dist_dice = "4d6 x 10m"
    else:
        dist_rolls = roll_individual(2, 6, rng=generator)
        dist_dice = "2d6 x 10m"
    distance_meters = sum(dist_rolls) * 10

    # Surprise check (1d6 per side, surprised on 1-2)
    party_surp = roll_dice(1, 6, rng=generator)
    foe_surp = roll_dice(1, 6, rng=generator)
    party_surprised = party_surp <= 2
    foe_surprised = foe_surp <= 2
    if party_surprised and foe_surprised:
        surprise_summary = "Mutual surprise — tense standoff (both hesitate 1 turn)."
    elif party_surprised:
        surprise_summary = "Party surprised! Encounter acts first with 1 free melee turn."
    elif foe_surprised:
        surprise_summary = "Encounter surprised! Party gains 1 free melee turn or can evade."
    else:
        surprise_summary = "Neither side surprised; roll initiative / compare Dexterity."

    # Baseline 2d6 reaction check
    reaction_base = roll_reaction(
        game_data,
        charisma=10,
        pc_type="PSH",
        npc_type="PSH",
        offer_modifier=0,
        rng=generator,
    )
    demeanor = _demeanor_from_reaction_roll(int(reaction_base["clamped_roll"]))
    reaction_note = ""
    if enc_type == "android":
        reaction_note = "1978 rulebook: Androids view humans as a threat and fight to the death."
    reaction = {
        **reaction_base,
        "demeanor": demeanor,
        "referee_note": reaction_note,
    }

    combatants: list[dict[str, Any]] = []
    combat_summary: dict[str, Any] | None = None

    if enc_type in {"creature", "android"} and raw.get("creature"):
        creature = raw["creature"]
        enc_roll = raw["encounter_roll"]
        profile = creature.get("combat_profile") or {}
        stats = creature.get("stats") or {}

        for ind in enc_roll["individuals"]:
            idx = int(ind["index"])
            hp = int(ind["hp"])
            combatants.append(
                {
                    "index": idx,
                    "label": f"{creature['name']} #{idx}",
                    "max_hp": hp,
                    "current_hp": hp,
                    "rolls": list(ind["rolls"]),
                    "status": "active",
                }
            )

        attacks = [
            {
                "name": str(atk.get("name", "Attack")),
                "count": int(atk.get("count", 1)),
                "damage_dice": str(atk.get("damage_dice", "1d6")),
                "attack_type": str(atk.get("attack_type", "melee")),
                "poison_intensity": atk.get("poison_intensity"),
                "radiation_intensity": atk.get("radiation_intensity"),
                "mental_attack_ms": atk.get("mental_attack_ms"),
                "special_note": str(atk.get("special_note", "")),
            }
            for atk in profile.get("attacks", [])
        ]

        combat_summary = {
            "slug": creature["slug"],
            "name": creature["name"],
            "base_species": creature.get("base_species", ""),
            "armor_class": profile.get("armor_class", stats.get("armor_class", "")),
            "hit_dice": str(stats.get("hit_dice", "")),
            "movement": str(stats.get("movement", "")),
            "mental_strength": profile.get("mental_strength", 10),
            "attacks": attacks,
            "special_abilities": list(creature.get("special_abilities", [])),
            "immunities": list(profile.get("immunities", [])),
            "resistances": list(profile.get("resistances", [])),
            "special_tactics": str(profile.get("special_tactics", "")),
            "image_url": str(creature.get("image_url") or creature.get("image") or ""),
            "count": int(enc_roll["count"]),
            "total_hp": int(enc_roll["total_hp"]),
        }

    elif enc_type == "robot" and raw.get("robot"):
        arch = raw["robot"]["archetype"]
        mode = raw["robot"].get("operational_mode") or {}
        raw_hp = arch.get("hit_points")
        if isinstance(raw_hp, int) and raw_hp > 0:
            hp = raw_hp
            rolls = [hp]
        else:
            hd = int(arch.get("hit_dice") or 10)
            rolls = roll_individual(hd, 6, rng=generator)
            hp = sum(rolls)
        screen_hp = int(arch.get("energy_screen_hp") or 0)
        combatants.append(
            {
                "index": 1,
                "label": f"{arch['name']} #1",
                "max_hp": hp,
                "current_hp": hp,
                "energy_screen_hp": screen_hp,
                "rolls": rolls,
                "status": "active",
            }
        )
        combat_summary = {
            "slug": str(arch.get("id", "robot")),
            "name": str(arch.get("name", "Robotic Unit")),
            "base_species": f"Robotic Unit ({arch.get('category', 'General')})",
            "armor_class": arch.get("armor_class") if arch.get("armor_class") is not None else 3,
            "hit_dice": str(arch.get("hit_dice") or f"{hp} HP"),
            "movement": str(arch.get("movement") or "12m/turn"),
            "mental_strength": "Immune (Robotic)",
            "energy_screen_hp": screen_hp,
            "operational_mode": mode.get("name", "Programmed"),
            "control": str(arch.get("control", "")),
            "attacks": [
                {
                    "name": "Chassis / Mounted Armament",
                    "count": 1,
                    "damage_dice": "See chassis description",
                    "attack_type": "special",
                    "special_note": str(arch.get("description", ""))[:240],
                }
            ],
            "special_abilities": [
                {
                    "name": f"Mode: {mode.get('name', 'Programmed')}",
                    "description": str(mode.get("description", "")),
                },
                {
                    "name": "Control & Sensors",
                    "description": f"{arch.get('control', 'Standard')} | Sensors: {arch.get('sensors', 'Standard')}",
                },
            ],
            "immunities": ["Mental Attacks", "Poison", "Radiation"],
            "resistances": [],
            "special_tactics": str(arch.get("description", "")),
            "image_url": _robot_image_for_category(str(arch.get("category", ""))),
            "count": 1,
            "total_hp": hp,
        }

    elif enc_type == "tribesmen" and raw.get("tribesmen"):
        total_band = int(raw["tribesmen"]["count"])
        warrior_count = max(1, total_band // 3)
        tracked_count = min(warrior_count, max(4, min(10, party_size * 2)))
        for idx in range(1, tracked_count + 1):
            rolls = roll_individual(5, 6, rng=generator)
            hp = sum(rolls)
            combatants.append(
                {
                    "index": idx,
                    "label": f"Tribal Warrior #{idx}",
                    "max_hp": hp,
                    "current_hp": hp,
                    "rolls": rolls,
                    "status": "active",
                }
            )
        combat_summary = {
            "slug": "tribesmen",
            "name": f"Wasteland Tribesmen ({total_band} total, ~{warrior_count} warriors)",
            "base_species": "Pure Strain Humans / Humanoids",
            "armor_class": 7,
            "hit_dice": "5d6 (Frontline Warrior)",
            "movement": "12",
            "mental_strength": 10,
            "attacks": [
                {
                    "name": "Spear / Club",
                    "count": 1,
                    "damage_dice": "1d6",
                    "attack_type": "melee",
                    "special_note": "Standard tribal arms (WC 1).",
                },
                {
                    "name": "Crossbow / Bow",
                    "count": 1,
                    "damage_dice": "1d4 / 1d6",
                    "attack_type": "ranged",
                    "special_note": "Skirmishers fire from cover (WC 9).",
                },
            ],
            "special_abilities": [
                {
                    "name": "Tribal Band Structure",
                    "description": f"Total band numbers {total_band}; roughly one-third ({warrior_count}) are armed warriors. Showing HP checkboxes for {tracked_count} frontline fighters.",
                }
            ],
            "immunities": [],
            "resistances": [],
            "special_tactics": str(raw["tribesmen"].get("note", "")),
            "image_url": "",
            "count": tracked_count,
            "total_hp": sum(c["max_hp"] for c in combatants),
        }

    elif enc_type == "alliance" and raw.get("alliance"):
        alliance = raw["alliance"]
        patrol_size = (
            3
            if alliance.get("id") == "brotherhood-of-thought"
            else roll_dice(1, 6, rng=generator) + 1
        )
        for idx in range(1, patrol_size + 1):
            rolls = roll_individual(6, 6, rng=generator)
            hp = sum(rolls)
            combatants.append(
                {
                    "index": idx,
                    "label": f"{alliance['name']} Agent #{idx}",
                    "max_hp": hp,
                    "current_hp": hp,
                    "rolls": rolls,
                    "status": "active",
                }
            )
        combat_summary = {
            "slug": str(alliance.get("id", "alliance")),
            "name": f"{alliance['name']} Patrol ({patrol_size})",
            "base_species": "Cryptic Alliance Field Cell",
            "armor_class": 6,
            "hit_dice": "6d6 (Field Agent)",
            "movement": "12",
            "mental_strength": 12,
            "attacks": [
                {
                    "name": "Faction Sidearm / Blade",
                    "count": 1,
                    "damage_dice": "1d8 (or Ancient weapon)",
                    "attack_type": "melee/ranged",
                    "special_note": str(alliance.get("membership", ""))[:180],
                }
            ],
            "special_abilities": [
                {
                    "name": "Secret Sign",
                    "description": str(alliance.get("secret_sign", "None specified.")),
                },
                {
                    "name": "Faction Attitude & Goals",
                    "description": f"{alliance.get('attitude', '')} Goals: {alliance.get('goals', '')}",
                },
            ],
            "immunities": [],
            "resistances": [],
            "special_tactics": str(alliance.get("summary", "")),
            "image_url": "",
            "count": patrol_size,
            "total_hp": sum(c["max_hp"] for c in combatants),
        }

    # Threat assessment scaled against party_size
    total_hp = sum(int(c["max_hp"]) for c in combatants)
    if enc_type == "none":
        threat_level = "None"
        threat_note = "Quiet stretch of wasteland; good opportunity for scouting, scavenging, or camp."
    else:
        hp_per_pc = total_hp / max(1, party_size)
        if hp_per_pc < 20:
            threat_level = "Low"
            threat_note = f"Manageable skirmish for {party_size} explorers (~{int(hp_per_pc)} foe HP/PC)."
        elif hp_per_pc < 45:
            threat_level = "Moderate"
            threat_note = f"Solid tabletop fight for {party_size} explorers (~{int(hp_per_pc)} foe HP/PC)."
        elif hp_per_pc < 85:
            threat_level = "Dangerous"
            threat_note = f"High-risk encounter for {party_size} explorers (~{int(hp_per_pc)} foe HP/PC); consider parley or ambush."
        else:
            threat_level = "Deadly"
            threat_note = f"Extreme lethality for {party_size} explorers (~{int(hp_per_pc)} foe HP/PC); telegraph danger early!"

    salvage: dict[str, Any] | None = None
    if include_salvage and enc_type != "none":
        domars = roll_dice(max(1, party_size), 10, rng=generator) * 5
        salvage_roll = roll_salvage(rng=generator, data=game_data)
        matched = salvage_roll.get("matched_item")
        artifact_preview: dict[str, Any] | None = None
        if isinstance(matched, dict):
            artifact_preview = {
                "id": matched["id"],
                "secret_name": matched["name"],
                "category": matched["category"],
                "chart": matched.get("chart", "A"),
                "condition": salvage_roll["condition"],
                "identification_xp": get_artifact_identification_xp(
                    matched["id"], matched.get("category")
                ),
                "player_read_aloud": build_offline_artifact_read_aloud(
                    matched, salvage_roll["condition"], rng=generator
                ),
            }
        salvage = {
            "domars": domars,
            "salvage_roll": salvage_roll["roll"],
            "salvage_description": salvage_roll["description"],
            "condition": salvage_roll["condition"],
            "matched_artifact": artifact_preview,
            "bonus_curiosity": generator.choice(_CURIOSITY_FINDS),
        }

    return {
        "terrain": terrain_key,
        "terrain_label": str(raw["terrain_label"]),
        "roll": int(raw["roll"]),
        "encounter_type": enc_type,
        "name": str(raw["name"]),
        "note": str(raw.get("note", "")),
        "party_size": party_size,
        "starting_distance": {
            "meters": distance_meters,
            "dice": dist_dice,
            "rolls": dist_rolls,
        },
        "surprise": {
            "party_roll": party_surp,
            "party_surprised": party_surprised,
            "encounter_roll": foe_surp,
            "encounter_surprised": foe_surprised,
            "summary": surprise_summary,
        },
        "reaction": reaction,
        "combat_summary": combat_summary,
        "combatants": combatants,
        "threat_assessment": {
            "level": threat_level,
            "total_hp": total_hp,
            "combatant_count": len(combatants),
            "note": threat_note,
        },
        "salvage": salvage,
    }


def summarize_group_hazard_results(
    hazard_type: str,
    intensity: int,
    results: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute canonical Group Hazard summary counters and headline directly from resolved entries."""
    hazard_norm = str(hazard_type or "poison").strip().lower()
    unaffected_count = 0
    damaged_count = 0
    mutation_count = 0
    paralyzed_count = 0
    fatal_count = 0
    total_damage = 0

    for entry in results:
        is_fatal = bool(entry.get("fatal")) or bool(entry.get("is_death"))
        outcome = str(entry.get("outcome") or "").strip().lower()
        mut_triggered = bool(entry.get("mutation_triggered"))
        dmg = int(entry.get("damage_total") or 0)

        if is_fatal:
            fatal_count += 1
        elif outcome in ("paralyzed", "paralytic"):
            paralyzed_count += 1
        elif mut_triggered or outcome in ("mutation", "mutational_defect"):
            mutation_count += 1
        elif outcome == "damage":
            damaged_count += 1
            total_damage += dmg
        else:
            unaffected_count += 1

    parts: list[str] = []
    if fatal_count:
        parts.append(f"{fatal_count} fatal")
    if paralyzed_count:
        parts.append(f"{paralyzed_count} paralyzed")
    if mutation_count:
        parts.append(f"{mutation_count} mutation{'s' if mutation_count != 1 else ''}")
    if damaged_count:
        parts.append(f"{damaged_count} damaged ({total_damage} HP total)")
    if unaffected_count:
        parts.append(f"{unaffected_count} unaffected")
    headline = (
        f"{hazard_norm.title()} Intensity {intensity} vs {len(results)} "
        f"target{'s' if len(results) != 1 else ''}: {', '.join(parts)}."
    )
    return {
        "total_targets": len(results),
        "unaffected_count": unaffected_count,
        "damaged_count": damaged_count,
        "mutation_count": mutation_count,
        "paralyzed_count": paralyzed_count,
        "fatal_count": fatal_count,
        "total_damage": total_damage,
        "headline": headline,
    }


def resolve_group_hazard(
    game_data: GameData,
    hazard_type: str,
    intensity: int,
    targets: list[dict[str, Any]],
    *,
    paralytic: bool = False,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Resolve a 1978 Poison or Radiation Matrix hit across 1 to 10 tabletop targets."""
    hazard_norm = str(hazard_type or "").strip().lower()
    if hazard_norm not in {"poison", "radiation"}:
        raise ValueError(
            f"hazard_type must be 'poison' or 'radiation', got {hazard_type!r}"
        )
    if not isinstance(intensity, int) or isinstance(intensity, bool) or not (3 <= intensity <= 18):
        raise ValueError(f"intensity must be an integer between 3 and 18, got {intensity!r}")
    if not isinstance(targets, list) or not (1 <= len(targets) <= 10):
        raise ValueError("targets must be a list of 1 to 10 target objects")

    generator = _resolve_rng(rng)
    results: list[dict[str, Any]] = []

    for idx, target in enumerate(targets, start=1):
        if not isinstance(target, dict):
            raise ValueError(f"Target #{idx} must be a dict")
        raw_cn = target.get("constitution")
        if not isinstance(raw_cn, int) or isinstance(raw_cn, bool) or not (3 <= raw_cn <= 30):
            raise ValueError(
                f"Target #{idx} constitution must be an integer between 3 and 30, got {raw_cn!r}"
            )
        effective_cn = max(3, min(18, raw_cn))
        name = str(target.get("name") or f"Target #{idx}").strip() or f"Target #{idx}"
        char_id = target.get("char_id")
        anti_rad_serum = bool(target.get("anti_rad_serum", False))
        no_poison_resistance = bool(target.get("no_poison_resistance", False))
        poison_immune = bool(target.get("poison_immune", False))
        radiation_immune = bool(target.get("radiation_immune", False))

        if hazard_norm == "radiation":
            if anti_rad_serum:
                results.append(
                    {
                        "index": idx,
                        "char_id": char_id,
                        "name": name,
                        "constitution": raw_cn,
                        "effective_constitution": effective_cn,
                        "anti_rad_serum": True,
                        "result_code": "SERUM",
                        "outcome": "immune",
                        "label": "Neutralized by Anti-Radiation Serum",
                        "damage_dice": None,
                        "damage_rolls": [],
                        "damage_total": 0,
                        "fatal": False,
                        "is_death": False,
                        "mutation_triggered": False,
                        "rolled_mutation": None,
                        "death_check": None,
                        "note": "Anti-Radiation Serum neutralizes the radiation exposure.",
                        "matrix_result": None,
                    }
                )
                continue

            if radiation_immune:
                results.append(
                    {
                        "index": idx,
                        "char_id": char_id,
                        "name": name,
                        "constitution": raw_cn,
                        "effective_constitution": effective_cn,
                        "anti_rad_serum": False,
                        "result_code": "IMMUNE",
                        "outcome": "immune",
                        "label": "Immune to Radiation",
                        "damage_dice": None,
                        "damage_rolls": [],
                        "damage_total": 0,
                        "fatal": False,
                        "is_death": False,
                        "mutation_triggered": False,
                        "rolled_mutation": None,
                        "death_check": None,
                        "note": "Radiation Immunity neutralizes the radiation exposure.",
                        "matrix_result": None,
                    }
                )
                continue

            mat = resolve_radiation(
                game_data,
                intensity=intensity,
                constitution=effective_cn,
                roll_mutation_on_m=True,
                rng=generator,
            )
            is_fatal = bool(mat["is_death"])
            mut_triggered = bool(mat["mutation_triggered"])
            outcome = (
                "mutational_defect"
                if (mat["result_code"] == "D" and mut_triggered)
                else str(mat["outcome"])
            )
            dmg = int(mat["damage_total"] or 0)

            results.append(
                {
                    "index": idx,
                    "char_id": char_id,
                    "name": name,
                    "constitution": raw_cn,
                    "effective_constitution": effective_cn,
                    "anti_rad_serum": False,
                    "result_code": str(mat["result_code"]),
                    "outcome": outcome,
                    "label": str(mat["label"]),
                    "damage_dice": mat.get("damage_dice"),
                    "damage_rolls": list(mat.get("damage_rolls") or []),
                    "damage_total": dmg,
                    "fatal": is_fatal,
                    "is_death": is_fatal,
                    "mutation_triggered": mut_triggered,
                    "rolled_mutation": mat.get("rolled_mutation"),
                    "death_check": mat.get("death_check"),
                    "note": str(mat.get("note", "")),
                    "matrix_result": mat,
                }
            )
        else:
            if poison_immune and not no_poison_resistance:
                results.append(
                    {
                        "index": idx,
                        "char_id": char_id,
                        "name": name,
                        "constitution": raw_cn,
                        "effective_constitution": effective_cn,
                        "anti_rad_serum": False,
                        "paralytic": bool(paralytic),
                        "escalated_no_poison_resistance": False,
                        "antidote_window_rounds": 0,
                        "result_code": "IMMUNE",
                        "outcome": "immune",
                        "label": "Immune to Poison",
                        "damage_dice": None,
                        "damage_rolls": [],
                        "damage_total": 0,
                        "fatal": False,
                        "is_death": False,
                        "mutation_triggered": False,
                        "rolled_mutation": None,
                        "death_check": None,
                        "antidote_rule": "",
                        "note": "Poison Immunity neutralizes the poison exposure.",
                        "matrix_result": None,
                    }
                )
                continue

            mat = resolve_poison(
                game_data,
                intensity=intensity,
                constitution=effective_cn,
                rng=generator,
            )
            raw_is_death = bool(mat["is_death"])
            escalated = bool(no_poison_resistance and not raw_is_death)
            is_severe = raw_is_death or no_poison_resistance

            if is_severe and paralytic:
                outcome = "paralyzed"
                is_fatal = False
                dmg = 0
                result_code = "D" if raw_is_death else str(mat["result_code"])
                esc_suffix = " (escalated by No Resistance to Poison)" if escalated else ""
                label = f"Paralyzed (3 melee rounds — paralytic poison){esc_suffix}"
                note = (
                    f"Paralytic toxin immobilizes target for 3 melee rounds (non-fatal){esc_suffix}."
                )
                antidote_rounds = 3
            elif is_severe:
                outcome = "death"
                is_fatal = True
                dmg = 0
                result_code = "D"
                esc_suffix = " (escalated by No Resistance to Poison)" if escalated else ""
                label = (
                    f"Lethal — 2-round Antidote Window{esc_suffix}"
                    if escalated
                    else str(mat["label"])
                )
                note = (
                    f"No Resistance to Poison defect escalates Intensity {intensity} exposure to lethal "
                    "(2 melee rounds for antidote)."
                    if escalated
                    else str(mat.get("note", ""))
                )
                antidote_rounds = 2
            elif str(mat["outcome"]) == "damage":
                outcome = "damage"
                is_fatal = False
                dmg = int(mat["damage_total"] or 0)
                result_code = str(mat["result_code"])
                label = str(mat["label"])
                note = str(mat.get("note", ""))
                antidote_rounds = 0
            else:
                outcome = "no_effect"
                is_fatal = False
                dmg = 0
                result_code = str(mat["result_code"])
                label = str(mat["label"])
                note = str(mat.get("note", ""))
                antidote_rounds = 0

            results.append(
                {
                    "index": idx,
                    "char_id": char_id,
                    "name": name,
                    "constitution": raw_cn,
                    "effective_constitution": effective_cn,
                    "anti_rad_serum": False,
                    "paralytic": bool(paralytic),
                    "escalated_no_poison_resistance": escalated,
                    "antidote_window_rounds": antidote_rounds,
                    "result_code": result_code,
                    "outcome": outcome,
                    "label": label,
                    "damage_dice": mat.get("damage_dice") if outcome == "damage" else None,
                    "damage_rolls": list(mat.get("damage_rolls") or []) if outcome == "damage" else [],
                    "damage_total": dmg,
                    "fatal": is_fatal,
                    "is_death": is_fatal,
                    "mutation_triggered": False,
                    "rolled_mutation": None,
                    "death_check": None,
                    "antidote_rule": str(mat.get("antidote_rule", "")),
                    "note": note,
                    "matrix_result": mat,
                }
            )

    summary = summarize_group_hazard_results(hazard_norm, intensity, results)
    return {
        "hazard_type": hazard_norm,
        "intensity": intensity,
        "paralytic": bool(paralytic),
        "target_count": len(results),
        "results": results,
        "summary": summary,
    }


def roll_quick_mutations(
    game_data: GameData,
    category: str = "physical",
    count: int = 1,
    rng: random.Random | None = None,
) -> list[dict[str, Any]]:
    """Roll 1-5 distinct random 1978 Physical, Mental, Plant, or Defect mutations."""
    if not isinstance(count, int) or isinstance(count, bool) or not (1 <= count <= 5):
        raise ValueError(f"count must be an integer between 1 and 5, got {count!r}")

    cat_norm = str(category or "physical").strip().lower()
    if cat_norm == "defects":
        cat_norm = "defect"
    if cat_norm == "random":
        cat_norm = "any"

    valid_categories = {"physical", "mental", "plant", "defect", "any"}
    if cat_norm not in valid_categories:
        raise ValueError(
            f"Unknown mutation category {category!r}. Expected one of: {', '.join(sorted(valid_categories))}"
        )

    def _build_entries(
        raw_seq: tuple[dict[str, Any], ...],
        entry_category: str,
        *,
        defects_only: bool = False,
    ) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        for raw in raw_seq:
            if raw.get("number") is None:
                continue
            is_defect = bool(raw.get("isDefect", False))
            if defects_only and not is_defect:
                continue
            entries.append(
                {
                    "category": entry_category,
                    "number": int(raw["number"]),
                    "name": str(raw.get("name", "")).strip(),
                    "is_defect": is_defect,
                    "description": str(raw.get("description", "")),
                    "table_data": (
                        copy.deepcopy(raw["tableData"])
                        if raw.get("hasTable") and raw.get("tableData")
                        else None
                    ),
                }
            )
        return entries

    pool: list[dict[str, Any]] = []
    if cat_norm == "physical":
        pool = _build_entries(game_data.physical_mutations, "physical")
    elif cat_norm == "mental":
        pool = _build_entries(game_data.mental_mutations, "mental")
    elif cat_norm == "plant":
        pool = _build_entries(game_data.plant_mutations, "plant")
    elif cat_norm == "defect":
        pool = _build_entries(game_data.physical_mutations, "physical", defects_only=True) + _build_entries(
            game_data.mental_mutations, "mental", defects_only=True
        )
    else:
        pool = (
            _build_entries(game_data.physical_mutations, "physical")
            + _build_entries(game_data.mental_mutations, "mental")
            + _build_entries(game_data.plant_mutations, "plant")
        )

    if len(pool) < count:
        raise ValueError(
            f"Mutation pool '{cat_norm}' has only {len(pool)} entries; cannot draw {count}."
        )

    generator = _resolve_rng(rng)
    return [copy.deepcopy(entry) for entry in generator.sample(pool, k=count)]


def _pick_alliance_for_ids(
    game_data: GameData,
    preferred_ids: tuple[str, ...],
    rng: random.Random,
) -> dict[str, Any]:
    all_alliances = (
        list(game_data.alliances.get("alliances", []))
        if isinstance(game_data.alliances, dict)
        else []
    )
    by_id = {str(a["id"]): a for a in all_alliances}
    candidates = [by_id[aid] for aid in preferred_ids if aid in by_id]
    if not candidates:
        candidates = all_alliances
    picked = dict(rng.choice(candidates)) if candidates else {
        "id": "independent",
        "name": "Independent",
        "attitude": "Cautious",
        "secret_sign": "None",
        "goals": "Local survival",
    }
    return picked


def generate_wasteland_location(
    game_data: GameData,
    kind: str = "random",
    terrain: str = "ruins",
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Generate an authentic 1978 Gamma World location grounded in ``data/backstory.md``."""
    generator = _resolve_rng(rng)

    raw_kind = str(kind or "random").strip().lower()
    if raw_kind == "random":
        chosen_kind = generator.choice(_LOCATION_KINDS)
    elif raw_kind in _LOCATION_KINDS:
        chosen_kind = raw_kind
    else:
        raise ValueError(
            f"Unknown location kind {kind!r}. Valid kinds: random, {', '.join(_LOCATION_KINDS)}"
        )

    terrain_key = str(terrain or "ruins").strip().lower()
    if terrain_key not in TERRAIN_LABELS:
        valid_terrains = ", ".join(TERRAIN_LABELS.keys())
        raise ValueError(f"Unknown terrain {terrain!r}. Valid terrains: {valid_terrains}")
    terrain_label = TERRAIN_LABELS[terrain_key]

    prefixes, suffixes = _LOCATION_NAME_PARTS[chosen_kind]
    first_part = generator.choice(prefixes)
    second_part = generator.choice(suffixes)
    sep = "" if chosen_kind in {"village", "river_city"} else " "
    name = f"{first_part}{sep}{second_part}"

    # Population, operational state, security stage, radiation, and canonical Borg check
    population = 0
    warrior_count: int | None = None
    operational_state = "Active"
    state_note = ""
    security_stage = 1
    ambient_rad = 0
    borg_applicable = False

    if chosen_kind == "village":
        population = generator.randint(50, 500)
        warrior_count = max(10, population // 4)
        operational_state = "Inhabited Settlement"
        state_note = "Primitive frontier village (crossbows are typically the pinnacle of local arms)."
        security_stage = 1
        ambient_rad = generator.randint(3, 5) if terrain_key == "radioactive_zones" else 0
    elif chosen_kind == "tribe":
        population = generator.randint(120, 450)
        warrior_count = max(30, population // 3)
        operational_state = "Semi-Nomadic Encampment"
        state_note = "Oral-tradition clan governed by war and peace chiefs, linked to a broader tribal nation."
        security_stage = 1
        ambient_rad = generator.randint(3, 6) if terrain_key == "radioactive_zones" else 0
    elif chosen_kind == "band":
        population = generator.randint(18, 95)
        warrior_count = max(6, population // 3)
        operational_state = "Nomadic Camp"
        state_note = f"Mobile group under 100 strong; roughly one-third ({warrior_count}) are armed warriors."
        security_stage = 1
        ambient_rad = generator.randint(3, 6) if terrain_key == "radioactive_zones" else 0
    elif chosen_kind == "river_city":
        population = generator.randint(5000, 50000)
        warrior_count = max(400, population // 10)
        operational_state = "Bustling River Metropolis"
        state_note = "Rare cosmopolitan hub of PSH, Humanoids, Mutated Animals, and intelligent plants near a functioning Mech-Land."
        security_stage = generator.choice((1, 2))
        ambient_rad = 0
    elif chosen_kind == "mech_land":
        population = generator.randint(0, 35)
        operational_state = generator.choice(("Automated (Programmed)", "Claimed & Guarded"))
        state_note = "Pre-Collapse Robot Farm still canning food under central computer control with ecology and security bots."
        security_stage = generator.randint(1, 3)
        ambient_rad = generator.choice((0, 0, 3, 4))
    elif chosen_kind == "ancient_building":
        population = generator.randint(0, 20)
        operational_state = generator.choice(("Sealed Ruin", "Partially Powered", "Automated Security"))
        state_note = "Earthquake-proof pre-Collapse archive, lab, or depot with surviving electronic locks and automated defenders."
        security_stage = generator.randint(2, 4)
        ambient_rad = generator.choice((0, 0, 4, 6, 8, 10))
        borg_applicable = True
    elif chosen_kind == "fortification":
        operational_state, state_note = generator.choice(_FORTIFICATION_STATES)
        population = generator.randint(15, 90) if operational_state == "Manned" else 0
        security_stage = generator.randint(3, 5)
        ambient_rad = (
            generator.choice((0, 0, 5, 7, 9))
            if operational_state != "Manned"
            else generator.choice((0, 0, 0, 4))
        )
        borg_applicable = True
    else:  # spaceport
        operational_state = generator.choice(("Irradiated Ruin", "Active Perimeter", "Manned Hangar Enclave"))
        population = generator.randint(10, 60) if operational_state == "Manned Hangar Enclave" else 0
        state_note = "Primary 2322 Apocalypse target; heavily devastated and irradiated, yet reinforced hangars may hold aircraft or spacecraft."
        security_stage = generator.choice((4, 5))
        ambient_rad = generator.randint(7, 15)
        borg_applicable = True

    if terrain_key == "radioactive_zones" and ambient_rad < 6:
        ambient_rad = generator.randint(6, 14)

    # Canonical 1978 backstory.md 25% chance of 1-4 Defense/Attack Borg guards
    borg_roll: int | None = None
    borg_present = False
    borg_count = 0
    if borg_applicable:
        borg_roll = roll_dice(1, 100, rng=generator)
        if borg_roll <= 25:
            borg_present = True
            borg_count = roll_dice(1, 4, rng=generator)
    borg_ref = _get_defense_borg_stats(game_data)
    borg_guard_check = {
        "applicable": borg_applicable,
        "roll": borg_roll,
        "chance_percent": 25,
        "present": borg_present,
        "count": borg_count,
        "unit": str(borg_ref.get("name", "Defense/Attack Borg")),
        "stats_summary": (
            f"AC {borg_ref.get('armor_class', 1)} | {borg_ref.get('hit_points', 200)} HP | "
            f"{borg_ref.get('energy_screen_hp', 100)} HP Energy Screen | "
            f"{borg_ref.get('control', 'Stage V I.D.')}"
        ),
    }

    # Controlling / active Cryptic Alliance
    raw_alliance = _pick_alliance_for_ids(
        game_data, _LOCATION_ALLIANCE_PREFS[chosen_kind], generator
    )
    if chosen_kind == "village":
        presence = generator.choice(("Secret Base (Low-Tech Facade)", "Covert Watchers", "Open Patronage"))
    elif chosen_kind in {"fortification", "ancient_building", "spaceport"} and operational_state == "Depowered":
        presence = "Scouting Salvage Claim"
    elif chosen_kind == "mech_land":
        presence = generator.choice(("Claimed Harvest Monopoly", "Reverent Machine Watch", "Contested Access"))
    else:
        presence = generator.choice(("Open Rule", "Shadow Influence", "Active Enclave"))

    controlling_alliance = {
        "id": str(raw_alliance.get("id", "")),
        "name": str(raw_alliance.get("name", "Independent")),
        "presence": presence,
        "attitude": str(raw_alliance.get("attitude", "")),
        "secret_sign": str(raw_alliance.get("secret_sign", "None specified.")),
        "goals": str(raw_alliance.get("goals", "")),
    }

    # Local leader / shaman
    leader_name = f"{generator.choice(_NPC_FIRST_NAMES)} {generator.choice(_NPC_EPITHETS)}"
    leader_title = generator.choice(_LEADER_TITLES[chosen_kind])
    leader_type = (
        "Robotic Unit / AI"
        if ("Borg" in leader_title or "Android" in leader_title)
        else generator.choice(("Pure Strain Human", "Humanoid Mutant", "Mutated Animal"))
    )
    leader_item = generator.choice(
        (
            "Stage II color-coded pass-card worn as a talisman",
            "Battered laser pistol with 2 remaining charges",
            "Ancient megaphone / com-unit used to command awe",
            "Silver-chased staff topped with a blinking optical lens",
            "Sealed Medi-Kit guarded as the settlement's greatest treasure",
        )
    )
    leader = {
        "name": leader_name,
        "title": leader_title,
        "species_or_type": leader_type,
        "demeanor": generator.choice(("Wary & Calculating", "Pragmatic Trader", "Zealous & Guarded", "Weary but Honorable")),
        "notable_item": leader_item,
    }

    rad_note = (
        "Background radiation is negligible (Intensity 0)."
        if ambient_rad == 0
        else (
            f"Hard ambient radiation (Intensity {ambient_rad}/melee round in exposed pockets; "
            f"5%/day travel risk across irradiated approach)."
        )
    )

    read_aloud = generator.choice(_LOCATION_READ_ALOUDS[chosen_kind])

    # 3 concrete, tabletop-ready adventure hooks grounded in this exact location
    alliance_name = controlling_alliance["name"]
    hooks: list[str] = [
        (
            f"{leader['title']} {leader['name']} offers {roll_dice(3, 6, rng=generator) * 25} Domars "
            f"(or safe passage) if the party investigates unusual perimeter breaches threatening {name}."
        ),
        (
            f"Agents of {alliance_name} ({presence.lower()}) are quietly moving locked crates out of {name}; "
            f"spotting their secret sign could open an alliance—or trigger an ambush."
        ),
    ]
    if borg_present:
        hooks.append(
            f"Warning: {borg_count} active Defense/Attack Borg(s) patrol the inner perimeter; "
            f"bypassing them requires a Stage {security_stage}+ I.D. card, clever diversion, or buried maintenance shafts."
        )
    elif ambient_rad >= 7:
        hooks.append(
            f"The deepest vault inside {name} sits behind an Intensity {ambient_rad} hot-zone, "
            f"rumored to house an untouched pre-Collapse cache or intact vehicle."
        )
    else:
        hooks.append(
            f"A local scavenger claims a sealed service hatch beneath {name} responds to a "
            f"{_stage_id_label(game_data, security_stage)} credential."
        )

    # Small pre-rolled loot & physical feature cache
    cache_domars = roll_dice(3, 10, rng=generator) * (20 if chosen_kind in {"fortification", "spaceport", "river_city"} else 10)
    cache_curiosities = generator.sample(_CURIOSITY_FINDS, k=2)
    cache_artifact: dict[str, Any] | None = None
    if chosen_kind in {"ancient_building", "fortification", "spaceport", "mech_land"} or generator.random() < 0.5:
        rolled_art = roll_random_artifact(game_data, rng=generator)
        item = rolled_art["item"]
        cache_artifact = {
            "id": item["id"],
            "secret_name": item["name"],
            "category": item["category"],
            "chart": item.get("chart", "A"),
            "condition": rolled_art["condition"],
            "identification_xp": get_artifact_identification_xp(item["id"], item["category"]),
            "player_read_aloud": build_offline_artifact_read_aloud(
                item, rolled_art["condition"], rng=generator
            ),
        }

    notable_features = [
        state_note,
        f"Security clearance interface: {_stage_id_label(game_data, security_stage)}.",
        "Nearest Approach: remnant duralloy highway spur or overgrown pre-Collapse service track."
        if chosen_kind in {"mech_land", "ancient_building", "fortification", "spaceport"}
        else "Local Trade Post: barters water, bolts, hides, and wasteland gossip in Domars.",
    ]

    return {
        "name": name,
        "kind": chosen_kind,
        "kind_label": _LOCATION_KIND_LABELS[chosen_kind],
        "terrain": terrain_key,
        "terrain_label": terrain_label,
        "operational_state": operational_state,
        "population": population,
        "warrior_count": warrior_count,
        "controlling_alliance": controlling_alliance,
        "leader": leader,
        "security_stage_id": security_stage,
        "security_stage_label": _stage_id_label(game_data, security_stage),
        "borg_guard_check": borg_guard_check,
        "ambient_radiation_intensity": ambient_rad,
        "ambient_radiation_note": rad_note,
        "player_read_aloud": read_aloud,
        "adventure_hooks": hooks,
        "feature_cache": {
            "domars": cache_domars,
            "curiosities": cache_curiosities,
            "artifact": cache_artifact,
            "notable_features": notable_features,
        },
    }


def generate_treasure_hoard(
    game_data: GameData,
    tier: str = "ruin_locker",
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Roll a 1978 Gamma World treasure hoard with Domars, curiosities, and spoiler-free artifact handouts."""
    tier_norm = str(tier or "ruin_locker").strip().lower()
    if tier_norm not in _HOARD_TIER_CONFIG:
        valid = ", ".join(_HOARD_TIER_CONFIG.keys())
        raise ValueError(f"Unknown treasure hoard tier {tier!r}. Valid tiers: {valid}")

    cfg = _HOARD_TIER_CONFIG[tier_norm]
    generator = _resolve_rng(rng)

    d_count, d_sides, d_mult = cfg["domar_dice"]
    domars = roll_dice(d_count, d_sides, rng=generator) * d_mult
    g_count, g_sides = cfg["gold_dice"]
    gold = roll_dice(g_count, g_sides, rng=generator)

    cur_min, cur_max = cfg["curiosity_range"]
    cur_count = generator.randint(cur_min, cur_max)
    salvage_curiosities: list[dict[str, Any]] = []
    for _ in range(cur_count):
        s_roll = roll_salvage(rng=generator, data=game_data)
        salvage_curiosities.append(
            {
                "salvage_roll": s_roll["roll"],
                "description": s_roll["description"],
                "condition": s_roll["condition"],
                "curiosity_note": generator.choice(_CURIOSITY_FINDS),
            }
        )

    art_count = int(generator.choice(cfg["artifact_counts"]))
    artifacts: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for _ in range(art_count):
        chosen_cat = generator.choice(cfg["categories"])
        rolled = roll_random_artifact(game_data, category=chosen_cat, rng=generator)
        # Re-roll once on duplicate id for richer variety
        if rolled["item"]["id"] in seen_ids:
            chosen_cat = generator.choice(cfg["categories"])
            rolled = roll_random_artifact(game_data, category=chosen_cat, rng=generator)
        item = rolled["item"]
        seen_ids.add(str(item["id"]))
        cond = rolled["condition"]
        id_xp = get_artifact_identification_xp(str(item["id"]), item.get("category"))
        artifacts.append(
            {
                "id": str(item["id"]),
                "secret_name": str(item["name"]),
                "category": str(item["category"]),
                "category_label": str(rolled["category_label"]),
                "chart": str(item.get("chart") or "A"),
                "condition": cond,
                "identification_xp": id_xp,
                "power_source": item.get("power_source"),
                "weapon_class": item.get("weapon_class"),
                "armor_class": item.get("armor_class"),
                "damage": item.get("damage"),
                "range": item.get("range"),
                "shots_or_duration": item.get("shots_or_duration"),
                "referee_notes": str(item.get("description") or item.get("weight_or_notes") or ""),
                "image_url": item.get("image_url"),
                "mystery_image_url": rolled["mystery_image_url"],
                "player_read_aloud": build_offline_artifact_read_aloud(
                    item, cond, rng=generator
                ),
                "mystery_prompt": build_mystery_artifact_prompt(item, cond),
            }
        )

    return {
        "tier": tier_norm,
        "tier_label": str(cfg["label"]),
        "domars": domars,
        "gold": gold,
        "gold_domar_equivalent": gold * 5,
        "total_currency_domars": domars + gold * 5,
        "salvage_curiosities": salvage_curiosities,
        "artifacts": artifacts,
        "artifact_count": len(artifacts),
        "total_identification_xp": sum(int(a["identification_xp"]) for a in artifacts),
    }


def _find_alliance_by_slug(game_data: GameData, alliance_slug: str) -> dict[str, Any]:
    if not isinstance(game_data.alliances, dict):
        raise ValueError("Alliances dataset is not loaded")
    needle = alliance_slug.strip().lower()
    for alliance in game_data.alliances.get("alliances", []):
        if str(alliance.get("id", "")).lower() == needle:
            return dict(alliance)
        if str(alliance.get("name", "")).lower() == needle:
            return dict(alliance)
        if any(str(alias).lower() == needle for alias in alliance.get("aliases", [])):
            return dict(alliance)
    raise ValueError(f"Unknown Cryptic Alliance {alliance_slug!r}")


def generate_tabletop_npc(
    game_data: GameData,
    archetype: str = "random",
    alliance_slug: str | None = None,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Generate a ready-to-run 1978 tabletop NPC with stats, gear, mutations, and hooks."""
    generator = _resolve_rng(rng)

    raw_arch = str(archetype or "random").strip().lower()
    norm_arch = _ARCHETYPE_ALIASES.get(raw_arch)
    if norm_arch is None:
        raise ValueError(
            f"Unknown NPC archetype {archetype!r}. Expected one of: random, psh, humanoid, mutated_animal"
        )
    chosen_arch = (
        generator.choice(("psh", "humanoid", "mutated_animal"))
        if norm_arch == "random"
        else norm_arch
    )

    # Roll 1978 3d6 attributes
    ms = roll_dice(3, 6, rng=generator)
    intel = roll_dice(3, 6, rng=generator)
    dx = roll_dice(3, 6, rng=generator)
    ch = roll_dice(3, 6, rng=generator)
    cn = roll_dice(3, 6, rng=generator)
    ps = roll_dice(3, 6, rng=generator)

    if chosen_arch == "psh":
        ch = min(18, ch + 3)  # Canonical 1978 Pure Strain Human +3 Charisma bonus
        char_type_enum = CharacterType.PSH
        species = "Pure Strain Human"
        npc_type_key = "PSH"
    elif chosen_arch == "humanoid":
        char_type_enum = CharacterType.HUMANOID
        species = "Mutated Humanoid"
        npc_type_key = "Humanoid"
    else:
        char_type_enum = CharacterType.MUTATED_ANIMAL
        species = generator.choice(_NPC_MUTATED_ANIMALS)
        npc_type_key = "Mutated Animal"

    attr_model = Attributes(
        mental_strength=ms,
        intelligence=intel,
        dexterity=dx,
        charisma=ch,
        constitution=cn,
        physical_strength=ps,
    )
    modifiers = compute_derived_modifiers(
        attr_model, char_type_enum, game_data.attributes
    ).model_dump(mode="json")

    # Roll 1-3 mutations for Humanoids & Mutated Animals; 0 for Pure Strain Humans
    mutations: list[dict[str, Any]] = []
    if chosen_arch != "psh":
        mut_count = generator.randint(1, 3)
        phys_pool = [
            {
                "category": "physical",
                "number": int(m["number"]),
                "name": str(m["name"]),
                "is_defect": bool(m.get("isDefect", False)),
                "description": str(m.get("description", "")),
            }
            for m in game_data.physical_mutations
            if m.get("number") is not None
        ]
        ment_pool = [
            {
                "category": "mental",
                "number": int(m["number"]),
                "name": str(m["name"]),
                "is_defect": bool(m.get("isDefect", False)),
                "description": str(m.get("description", "")),
            }
            for m in game_data.mental_mutations
            if m.get("number") is not None
        ]
        combined_pool = phys_pool + ment_pool
        if combined_pool:
            mutations = [
                copy.deepcopy(m)
                for m in generator.sample(combined_pool, k=min(mut_count, len(combined_pool)))
            ]

    # HP: CN d6 (+2 HP per CN if Heightened Constitution)
    hp_rolls = roll_individual(cn, 6, rng=generator)
    max_hp = sum(hp_rolls)
    mut_names_lower = {m["name"].lower() for m in mutations}
    if any("heightened constitution" in n for n in mut_names_lower):
        max_hp += cn * 2

    # Gear & AC calculation (respecting natural carapace / heightened dexterity + shield)
    weapon = dict(generator.choice(_NPC_WEAPONS))
    armor = dict(generator.choice(_NPC_ARMORS))
    has_shield = generator.random() < 0.45
    effective_ac = int(armor["base_ac"])
    if any("total carapace" in n or "heightened dexterity" in n for n in mut_names_lower):
        effective_ac = min(effective_ac, 4)
    elif any("partial carapace" in n for n in mut_names_lower):
        effective_ac = min(effective_ac, 6)
    if has_shield:
        effective_ac = max(1, effective_ac - 1)

    # Cryptic Alliance affiliation
    if alliance_slug:
        raw_alliance = _find_alliance_by_slug(game_data, alliance_slug)
    else:
        raw_alliance = _pick_alliance_for_ids(
            game_data, _NPC_ALLIANCE_POOLS[chosen_arch], generator
        )
    alliance_info = {
        "id": str(raw_alliance.get("id", "")),
        "name": str(raw_alliance.get("name", "Independent")),
        "secret_sign": str(raw_alliance.get("secret_sign", "None specified.")),
        "attitude": str(raw_alliance.get("attitude", "")),
        "goals": str(raw_alliance.get("goals", "")),
    }

    # Baseline 2d6 reaction & demeanor
    reaction = roll_reaction(
        game_data,
        charisma=10,
        pc_type="PSH",
        npc_type=npc_type_key,
        offer_modifier=0,
        rng=generator,
    )
    demeanor = _demeanor_from_reaction_roll(int(reaction["clamped_roll"]))

    npc_name = f"{generator.choice(_NPC_FIRST_NAMES)} {generator.choice(_NPC_EPITHETS)}"
    role = generator.choice(_NPC_ROLES)
    motivation = generator.choice(_NPC_MOTIVATIONS)
    rumor_hook = generator.choice(_NPC_RUMORS)

    return {
        "name": npc_name,
        "archetype": chosen_arch,
        "character_type": char_type_enum.value,
        "species": species,
        "role": role,
        "attributes": {
            "physical_strength": ps,
            "dexterity": dx,
            "constitution": cn,
            "intelligence": intel,
            "mental_strength": ms,
            "charisma": ch,
        },
        "modifiers": modifiers,
        "max_hp": max_hp,
        "current_hp": max_hp,
        "hp_rolls": hp_rolls,
        "armor_class": effective_ac,
        "weapon": weapon,
        "armor": armor,
        "shield": has_shield,
        "mutations": mutations,
        "psh_traits": (
            [
                "Unmutated Pure Strain Human (+3 Charisma included)",
                "Automatic Stage I Robot Recognition",
            ]
            if chosen_arch == "psh"
            else []
        ),
        "alliance": alliance_info,
        "attitude": {
            "demeanor": demeanor,
            "reaction_roll": reaction["raw_roll"],
            "clamped_roll": reaction["clamped_roll"],
            "reaction": reaction["reaction"],
        },
        "motivation": motivation,
        "rumor_hook": rumor_hook,
    }


def _collect_secret_artifacts(packet: dict[str, Any]) -> list[dict[str, Any]]:
    """Collect every rolled artifact across hoards, locations, and encounter salvage."""
    collected: list[dict[str, Any]] = []
    for hoard in packet.get("hoards") or []:
        if isinstance(hoard, dict):
            for art in hoard.get("artifacts") or []:
                if isinstance(art, dict):
                    collected.append(art)
    for loc in packet.get("locations") or []:
        if isinstance(loc, dict):
            cache = loc.get("feature_cache") or {}
            if isinstance(cache, dict) and isinstance(cache.get("artifact"), dict):
                collected.append(cache["artifact"])
    for enc in packet.get("encounters") or []:
        if isinstance(enc, dict):
            salvage = enc.get("salvage") or {}
            if isinstance(salvage, dict) and isinstance(salvage.get("matched_artifact"), dict):
                collected.append(salvage["matched_artifact"])
    return collected


def export_prep_packet_markdown(packet: dict[str, Any]) -> str:
    """Render a printable Markdown tabletop session packet with Referee & Player sections."""
    if hasattr(packet, "model_dump"):
        data = packet.model_dump(mode="json")  # type: ignore[union-attr]
    else:
        data = dict(packet)

    title = str(data.get("title") or "Gamma World Session Prep Packet").strip()
    campaign_name = str(data.get("campaign_name") or "Gamma World 2471").strip()
    session_number = data.get("session_number", 1)
    sector_notes = str(data.get("sector_notes") or "").strip()
    referee_notes = str(data.get("referee_notes") or "").strip()
    locations = list(data.get("locations") or [])
    encounters = list(data.get("encounters") or [])
    npcs = list(data.get("npcs") or [])
    hoards = list(data.get("hoards") or [])
    handouts = list(data.get("handouts") or [])

    lines: list[str] = [
        f"# {title}",
        f"**Campaign:** {campaign_name} | **Session:** #{session_number}",
        "",
        "---",
        "",
        "# REFEREE EYES ONLY",
        "",
    ]

    if sector_notes:
        lines.extend(["## Sector & Session Overview", "", sector_notes, ""])

    # Locations (Referee details)
    lines.append("## Prepared Locations")
    lines.append("")
    if not locations:
        lines.append("_No prepared locations added yet._")
        lines.append("")
    else:
        for idx, loc in enumerate(locations, start=1):
            if not isinstance(loc, dict):
                continue
            loc_name = loc.get("name", f"Location #{idx}")
            kind_label = loc.get("kind_label") or loc.get("kind", "Site")
            terrain_label = loc.get("terrain_label") or loc.get("terrain", "")
            lines.append(f"### {idx}. {loc_name} ({kind_label} — {terrain_label})")
            op_state = loc.get("operational_state", "Active")
            pop = loc.get("population", 0)
            lines.append(f"- **Operational State:** {op_state} | **Population:** {pop}")
            alliance = loc.get("controlling_alliance") or {}
            if isinstance(alliance, dict) and alliance.get("name"):
                lines.append(
                    f"- **Controlling Alliance:** {alliance['name']} ({alliance.get('presence', 'Active')}) — "
                    f"Secret Sign: {alliance.get('secret_sign', 'None')}"
                )
                if alliance.get("attitude"):
                    lines.append(f"  - *Attitude:* {alliance['attitude']}")
            leader = loc.get("leader") or {}
            if isinstance(leader, dict) and leader.get("name"):
                lines.append(
                    f"- **Local Leader:** {leader.get('title', 'Leader')} {leader['name']} "
                    f"({leader.get('species_or_type', '')}; {leader.get('demeanor', '')})"
                )
            lines.append(
                f"- **Security Tier:** Stage {loc.get('security_stage_id', 1)} "
                f"({loc.get('security_stage_label', '')}) | "
                f"**Ambient Radiation:** Intensity {loc.get('ambient_radiation_intensity', 0)}"
            )
            borg = loc.get("borg_guard_check") or {}
            if isinstance(borg, dict) and borg.get("applicable"):
                if borg.get("present"):
                    lines.append(
                        f"- **Defense/Attack Borg Guards:** YES — {borg.get('count', 1)} unit(s) "
                        f"(Roll {borg.get('roll')}/100 <= 25%; {borg.get('stats_summary', '')})"
                    )
                else:
                    lines.append(
                        f"- **Defense/Attack Borg Guards:** None detected (Roll {borg.get('roll')}/100 > 25%)"
                    )
            hooks = loc.get("adventure_hooks") or []
            if hooks:
                lines.append("- **Adventure Hooks:**")
                for hook in hooks:
                    lines.append(f"  - {hook}")
            cache = loc.get("feature_cache") or {}
            if isinstance(cache, dict):
                cache_domars = cache.get("domars", 0)
                cache_art = cache.get("artifact")
                art_note = (
                    f" | Secret Artifact: **{cache_art.get('secret_name', 'Unknown')}** "
                    f"(Chart {cache_art.get('chart', 'A')}, ID XP {cache_art.get('identification_xp', 0)})"
                    if isinstance(cache_art, dict)
                    else ""
                )
                lines.append(f"- **Cache:** {cache_domars} Domars{art_note}")
            lines.append("")

    # Encounters (with HP checkboxes)
    lines.append("## Prepared Encounters (Hit-Point Checkboxes)")
    lines.append("")
    if not encounters:
        lines.append("_No prepared encounters added yet._")
        lines.append("")
    else:
        for idx, enc in enumerate(encounters, start=1):
            if not isinstance(enc, dict):
                continue
            enc_name = enc.get("name", f"Encounter #{idx}")
            t_label = enc.get("terrain_label") or enc.get("terrain", "")
            roll_num = enc.get("roll")
            roll_str = f", d20={roll_num}" if roll_num is not None else ""
            lines.append(f"### {idx}. {enc_name} ({t_label}{roll_str})")
            dist = enc.get("starting_distance") or {}
            surp = enc.get("surprise") or {}
            react = enc.get("reaction") or {}
            lines.append(
                f"- **Distance:** {dist.get('meters', '?')}m | "
                f"**Surprise:** {surp.get('summary', 'Roll 1d6')} | "
                f"**Baseline Reaction:** {react.get('demeanor', react.get('reaction', 'Uncertain'))}"
            )
            cs = enc.get("combat_summary") or {}
            if isinstance(cs, dict) and cs:
                lines.append(
                    f"- **Stats:** AC {cs.get('armor_class', '?')} | HD {cs.get('hit_dice', '?')} | "
                    f"Move {cs.get('movement', '?')} | MS {cs.get('mental_strength', '?')}"
                )
                atks = cs.get("attacks") or []
                if atks:
                    atk_summary = "; ".join(
                        f"{a.get('name', 'Attack')} ({a.get('damage_dice', '?')})"
                        for a in atks
                        if isinstance(a, dict)
                    )
                    lines.append(f"- **Attacks:** {atk_summary}")
            combatants = enc.get("combatants") or []
            if combatants:
                lines.append("- **Hit Point Tracker:**")
                for unit in combatants:
                    if not isinstance(unit, dict):
                        continue
                    label = unit.get("label", "Combatant")
                    mhp = unit.get("max_hp", 0)
                    screen = unit.get("energy_screen_hp")
                    screen_str = f" | Screen: {screen} HP" if screen else ""
                    lines.append(f"  - [ ] **{label}** — {mhp} HP{screen_str} (Current: _____ / {mhp})")
            salvage = enc.get("salvage")
            if isinstance(salvage, dict):
                lines.append(
                    f"- **Victory Salvage:** {salvage.get('domars', 0)} Domars; "
                    f"d100={salvage.get('salvage_roll', '?')} ({salvage.get('salvage_description', '')})"
                )
                m_art = salvage.get("matched_artifact")
                if isinstance(m_art, dict):
                    lines.append(
                        f"  - *Secret Artifact:* **{m_art.get('secret_name')}** "
                        f"(Chart {m_art.get('chart', 'A')}, ID XP {m_art.get('identification_xp', 0)})"
                    )
            lines.append("")

    # NPCs
    lines.append("## Prepared NPCs")
    lines.append("")
    if not npcs:
        lines.append("_No prepared NPCs added yet._")
        lines.append("")
    else:
        for idx, npc in enumerate(npcs, start=1):
            if not isinstance(npc, dict):
                continue
            lines.append(
                f"### {idx}. {npc.get('name', f'NPC #{idx}')} "
                f"({npc.get('species', npc.get('character_type', 'NPC'))} — {npc.get('role', 'Wanderer')})"
            )
            attrs = npc.get("attributes") or {}
            lines.append(
                f"- **Attributes:** PS {attrs.get('physical_strength', '?')} | "
                f"DX {attrs.get('dexterity', '?')} | CN {attrs.get('constitution', '?')} | "
                f"IN {attrs.get('intelligence', '?')} | MS {attrs.get('mental_strength', '?')} | "
                f"CH {attrs.get('charisma', '?')}"
            )
            weapon = npc.get("weapon") or {}
            armor = npc.get("armor") or {}
            shield_str = " + Shield" if npc.get("shield") else ""
            lines.append(
                f"- **Combat:** HP {npc.get('max_hp', '?')} | AC {npc.get('armor_class', '?')} | "
                f"Weapon: {weapon.get('name', 'None')} ({weapon.get('damage_dice', '?')}) | "
                f"Armor: {armor.get('name', 'None')}{shield_str}"
            )
            muts = npc.get("mutations") or []
            if muts:
                mut_list = ", ".join(
                    f"{m.get('name', '')}{' (D)' if m.get('is_defect') else ''}"
                    for m in muts
                    if isinstance(m, dict)
                )
                lines.append(f"- **Mutations:** {mut_list}")
            else:
                lines.append("- **Mutations:** None (Pure Strain Human)")
            alliance = npc.get("alliance") or {}
            if isinstance(alliance, dict) and alliance.get("name"):
                lines.append(
                    f"- **Cryptic Alliance:** {alliance['name']} (Secret Sign: {alliance.get('secret_sign', 'None')})"
                )
            att = npc.get("attitude") or {}
            lines.append(
                f"- **Attitude:** {att.get('demeanor', 'Uncertain')} | "
                f"**Motivation:** {npc.get('motivation', '')}"
            )
            if npc.get("rumor_hook"):
                lines.append(f"- **Wasteland Rumor / Hook:** {npc['rumor_hook']}")
            lines.append("")

    # Treasure Hoards & Secret Artifact Identities
    lines.append("## Treasure Hoards & Secret Artifact Identities")
    lines.append("")
    if not hoards:
        lines.append("_No prepared treasure hoards added yet._")
        lines.append("")
    else:
        for idx, hoard in enumerate(hoards, start=1):
            if not isinstance(hoard, dict):
                continue
            lines.append(f"### {idx}. {hoard.get('tier_label', hoard.get('tier', 'Treasure Hoard'))}")
            lines.append(
                f"- **Currency:** {hoard.get('domars', 0)} Domars, {hoard.get('gold', 0)} Gold "
                f"({hoard.get('total_currency_domars', 0)} Domars total value)"
            )
            curios = hoard.get("salvage_curiosities") or []
            if curios:
                lines.append("- **Salvage Curiosities:**")
                for cur in curios:
                    if isinstance(cur, dict):
                        lines.append(
                            f"  - d100={cur.get('salvage_roll', '?')}: {cur.get('description', '')}"
                        )
            arts = hoard.get("artifacts") or []
            if arts:
                lines.append("- **Ancient Artifacts (SECRET REFEREE KEY):**")
                for a_idx, art in enumerate(arts, start=1):
                    if not isinstance(art, dict):
                        continue
                    cond = art.get("condition") or {}
                    cond_str = (
                        f"{cond.get('condition', 'Fair')} ({cond.get('chance_of_functioning', 40)}%)"
                        if isinstance(cond, dict)
                        else str(cond)
                    )
                    lines.append(
                        f"  {a_idx}. **{art.get('secret_name', 'Unknown Artifact')}** — "
                        f"Chart {art.get('chart', 'A')} | Condition: {cond_str} | "
                        f"ID XP: {art.get('identification_xp', 0)} XP"
                    )
                    if art.get("referee_notes"):
                        lines.append(f"     - *Notes:* {art['referee_notes']}")
            lines.append("")

    if referee_notes:
        lines.extend(["## Referee Private Notes", "", referee_notes, ""])

    # ==================== PLAYER HANDOUTS SECTION ====================
    lines.extend(
        [
            "---",
            "",
            "# PLAYER READ-ALOUD HANDOUTS",
            "",
            "> *Read aloud or print separately for players. Contains zero hidden faction spoilers or secret Ancient artifact names.*",
            "",
        ]
    )

    # Location Sensory Read-Alouds
    loc_read_alouds = [
        loc
        for loc in locations
        if isinstance(loc, dict) and str(loc.get("player_read_aloud") or "").strip()
    ]
    if loc_read_alouds:
        lines.append("## Location Sensory Descriptions (Read Aloud)")
        lines.append("")
        for loc in loc_read_alouds:
            lines.append(f"### {loc.get('name', 'Wasteland Site')}")
            lines.append(f"> {str(loc['player_read_aloud']).strip()}")
            lines.append("")

    # Spoiler-Free Mystery Artifact Descriptions
    all_artifacts = _collect_secret_artifacts(data)
    if all_artifacts:
        lines.append("## Unidentified Ancient Relics (Spoiler-Free Descriptions)")
        lines.append("")
        for a_idx, art in enumerate(all_artifacts, start=1):
            cond = art.get("condition") or {}
            cond_label = (
                cond.get("condition", "Fair") if isinstance(cond, dict) else str(cond)
            )
            chart = art.get("chart", "A")
            read_aloud = str(art.get("player_read_aloud") or "").strip()
            if not read_aloud:
                read_aloud = build_offline_artifact_read_aloud(art, cond)
            lines.append(f"### Unidentified Relic #{a_idx} (Condition: {cond_label} | Complexity Chart {chart})")
            lines.append(f"> {read_aloud}")
            lines.append("")

    # Custom Player Handouts
    if handouts:
        lines.append("## Custom Player Handouts")
        lines.append("")
        for h_idx, handout in enumerate(handouts, start=1):
            if isinstance(handout, dict):
                h_title = str(handout.get("title") or f"Handout #{h_idx}")
                h_body = str(handout.get("body") or handout.get("text") or "").strip()
                lines.append(f"### {h_title}")
                lines.append(f"> {h_body}" if h_body else "_(empty handout)_")
                lines.append("")
            elif isinstance(handout, str) and handout.strip():
                lines.append(f"### Handout #{h_idx}")
                lines.append(f"> {handout.strip()}")
                lines.append("")

    if not loc_read_alouds and not all_artifacts and not handouts:
        lines.append("_No player read-aloud handouts attached to this packet yet._")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"
