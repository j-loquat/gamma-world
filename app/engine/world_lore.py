"""1978 Gamma World (2471 AD) Living World, Lore Codex, Faction Standing, & Weird Wasteland Engine.

Pure Python rules & world-building module (no FastAPI imports). All public
functions are deterministic when given an explicit ``random.Random`` instance
and never mutate caller-owned ``CharacterSheet`` objects.
"""

from __future__ import annotations

import copy
import hashlib
import random
import re
from typing import Any

from app.engine.characters import CharacterSheet, CharacterType
from app.engine.data_store import GameData
from app.engine.dice import roll_dice
from app.engine.experience import award_experience
from app.engine.nemeses import get_campaign_nemeses_view
from app.engine.solo_campaign import (
    ALLIANCE_EMBLEM_GLYPHS as ALLIANCE_EMBLEM_GLYPHS,
    ALLIANCE_EMBLEM_URLS as ALLIANCE_EMBLEM_URLS,
    CampaignConflictError,
    compute_haven_prosperity,
    extract_permanent_explorer_flags,
    get_active_campaign,
    get_campaign_faction_reputation,
    get_campaign_spine_status,
    get_campaign_summary,
    get_faction_clocks_view,
    get_frontier_memory_view,
    has_active_campaign,
    resolve_alliance_emblem_url as resolve_alliance_emblem_url,
)
from app.engine.workshop import get_active_companion_robot

# ---------------------------------------------------------------------------
# 1. Illustrated Scene Registry (assets/images/scenes/*.webp)
# ---------------------------------------------------------------------------

SCENE_IMAGE_BY_TERRAIN: dict[str, str] = {
    "clear": "/assets/images/scenes/terrain-clear.webp",
    "forest": "/assets/images/scenes/terrain-forest.webp",
    "mountains": "/assets/images/scenes/terrain-mountains.webp",
    "desert": "/assets/images/scenes/terrain-desert.webp",
    "water_areas": "/assets/images/scenes/terrain-water_areas.webp",
    "ruins": "/assets/images/scenes/terrain-ruins.webp",
    "radioactive_zones": "/assets/images/scenes/terrain-radioactive_zones.webp",
}

SCENE_IMAGE_BY_POI: dict[str, str] = {
    "settlement": "/assets/images/scenes/poi-settlement.webp",
    "vault_objective": "/assets/images/scenes/poi-vault.webp",
    "medical_bunker": "/assets/images/scenes/poi-medical-bunker.webp",
    "alliance_outpost": "/assets/images/scenes/poi-alliance-outpost.webp",
    "rad_hotspot": "/assets/images/scenes/terrain-radioactive_zones.webp",
    "ruin_cache": "/assets/images/scenes/terrain-ruins.webp",
    "mech_land": "/assets/images/scenes/poi-mech-land.webp",
}

WORLD_ATLAS_HERO_IMAGE = "/assets/images/scenes/world-atlas-hero.webp"

CAMPFIRE_SCENE_IMAGE = "/assets/images/scenes/scene-wasteland-campfire.webp"
HOMECOMING_VICTORY_SCENE_IMAGE = "/assets/images/scenes/scene-homecoming-victory.webp"
HOMECOMING_EVAC_SCENE_IMAGE = "/assets/images/scenes/scene-homecoming-evac.webp"

HAVEN_TIER_SCENE_IMAGES: dict[int, str] = {
    0: "/assets/images/scenes/poi-settlement.webp",
    1: "/assets/images/scenes/haven-tier-1-outpost.webp",
    2: "/assets/images/scenes/haven-tier-2-beacon.webp",
    3: "/assets/images/scenes/haven-tier-3-bastion.webp",
}


def resolve_haven_scene_image(prosperity_tier: int | None = 0) -> str:
    """Resolve the evolving Haven Outpost banner illustration for prosperity tier 0..3."""
    try:
        tier = int(prosperity_tier) if prosperity_tier is not None else 0
    except (TypeError, ValueError):
        tier = 0
    return HAVEN_TIER_SCENE_IMAGES[max(0, min(3, tier))]


def resolve_scene_image(
    terrain: str | None = None,
    *,
    poi: str | None = None,
    event_type: str | None = None,
    vignette_id: str | None = None,
) -> str:
    """Resolve the atmospheric vintage 1978 scene illustration URL for a hex or event."""
    if vignette_id:
        vig = VIGNETTE_BY_ID.get(str(vignette_id).strip())
        if vig and vig.get("scene_image"):
            return str(vig["scene_image"])
    if (
        str(event_type or "").strip().lower() == "camp"
        and str(poi or "").strip().lower() != "settlement"
    ):
        return CAMPFIRE_SCENE_IMAGE
    if event_type == "alliance" or poi == "alliance_outpost":
        return SCENE_IMAGE_BY_POI["alliance_outpost"]
    if event_type == "vault_objective" or poi == "vault_objective":
        return SCENE_IMAGE_BY_POI["vault_objective"]
    if event_type == "medical_bunker" or poi == "medical_bunker":
        return SCENE_IMAGE_BY_POI["medical_bunker"]
    if event_type == "settlement" or poi == "settlement":
        return SCENE_IMAGE_BY_POI["settlement"]
    if event_type == "radiation" or poi == "rad_hotspot":
        return SCENE_IMAGE_BY_POI["rad_hotspot"]
    if poi and poi in SCENE_IMAGE_BY_POI:
        return SCENE_IMAGE_BY_POI[poi]
    t_key = str(terrain or "clear").strip().lower()
    return SCENE_IMAGE_BY_TERRAIN.get(t_key, SCENE_IMAGE_BY_TERRAIN["clear"])


# ---------------------------------------------------------------------------
# 2. Named Sector Profiles & 84+ Wasteland Landmarks
# ---------------------------------------------------------------------------

SECTOR_ATLAS: tuple[dict[str, Any], ...] = (
    {
        "id": "sector-7-shattered-spire",
        "name": "Sector 7: The Shattered Spire",
        "tagline": "Fallen orbital relay tower surrounded by overgrown commuter highways and restless scavengers.",
        "vibe": "Classic mixed ruins, amber prairie, and hidden subterranean vaults.",
        "difficulty": "Frontier",
        "primary_biome": "ruins",
        "scene_image": "/assets/images/scenes/sector-7-shattered-spire.webp",
        "rad_range": (6, 10),
        "terrain_weights": {
            "clear": 24,
            "forest": 18,
            "mountains": 12,
            "desert": 12,
            "water_areas": 10,
            "ruins": 18,
            "radioactive_zones": 6,
        },
    },
    {
        "id": "glass-crater-basin",
        "name": "Glass Crater Basin",
        "tagline": "A fusion-scarred depression from April 17, 2322 ringed by trinitite flats and bold relic hunters.",
        "vibe": "High-stakes isotope craters, desert vitrification, and Radioactivist shrines.",
        "difficulty": "Deadzone",
        "primary_biome": "radioactive_zones",
        "scene_image": "/assets/images/scenes/sector-glass-crater-basin.webp",
        "rad_range": (8, 14),
        "terrain_weights": {
            "clear": 10,
            "forest": 6,
            "mountains": 12,
            "desert": 28,
            "water_areas": 4,
            "ruins": 14,
            "radioactive_zones": 26,
        },
    },
    {
        "id": "bramble-verge",
        "name": "Bramble Verge",
        "tagline": "Bioluminescent timberlands swallowing pre-Cataclysm suburbs and runaway Mech-Land hedgerows.",
        "vibe": "Mutant flora, dense timber shadows, and Brotherhood of Thought safe trails.",
        "difficulty": "Frontier",
        "primary_biome": "forest",
        "scene_image": "/assets/images/scenes/sector-bramble-verge.webp",
        "rad_range": (6, 9),
        "terrain_weights": {
            "clear": 18,
            "forest": 36,
            "mountains": 10,
            "desert": 4,
            "water_areas": 16,
            "ruins": 12,
            "radioactive_zones": 4,
        },
    },
    {
        "id": "rustbelt-deadlands",
        "name": "Rustbelt Deadlands",
        "tagline": "Skeletal factory yards and collapsed duralloy overpasses patrolled by erratic Ancient service drones.",
        "vibe": "Heavy salvage yards, rogue robotic protocols, and Iron Society ambush lanes.",
        "difficulty": "Hazardous",
        "primary_biome": "ruins",
        "scene_image": "/assets/images/scenes/sector-rustbelt-deadlands.webp",
        "rad_range": (7, 12),
        "terrain_weights": {
            "clear": 16,
            "forest": 8,
            "mountains": 12,
            "desert": 18,
            "water_areas": 6,
            "ruins": 28,
            "radioactive_zones": 12,
        },
    },
    {
        "id": "old-metro-floodplain",
        "name": "Old Metro Floodplain",
        "tagline": "Half-drowned subway concourses and sunken barge channels humming with marsh mutagens.",
        "vibe": "Brackish causeways, sunken transit caches, and amphibious predators.",
        "difficulty": "Hazardous",
        "primary_biome": "water_areas",
        "scene_image": "/assets/images/scenes/sector-old-metro-floodplain.webp",
        "rad_range": (6, 11),
        "terrain_weights": {
            "clear": 12,
            "forest": 18,
            "mountains": 6,
            "desert": 4,
            "water_areas": 34,
            "ruins": 20,
            "radioactive_zones": 6,
        },
    },
    {
        "id": "cinder-ridge-sector",
        "name": "Cinder Ridge Sector",
        "tagline": "Jagged volcanic-scarred basalt passes guarding sealed Cold-War style Ancient mountain bunkers.",
        "vibe": "Highland switchbacks, buried triage clinics, and steep ambush crags.",
        "difficulty": "Hazardous",
        "primary_biome": "mountains",
        "scene_image": "/assets/images/scenes/sector-cinder-ridge.webp",
        "rad_range": (7, 12),
        "terrain_weights": {
            "clear": 14,
            "forest": 12,
            "mountains": 36,
            "desert": 14,
            "water_areas": 6,
            "ruins": 10,
            "radioactive_zones": 8,
        },
    },
    {
        "id": "mech-land-fringe-44",
        "name": "Mech-Land Fringe 44",
        "tagline": "Perimeter of a still-active automated robot farm where glowing crops grow behind humming duralloy fences.",
        "vibe": "Surreal retro-tech agriculture, Followers of the Voice pilgrims, and preserved rations.",
        "difficulty": "Frontier",
        "primary_biome": "clear",
        "scene_image": "/assets/images/scenes/poi-mech-land.webp",
        "rad_range": (6, 10),
        "terrain_weights": {
            "clear": 34,
            "forest": 22,
            "mountains": 8,
            "desert": 8,
            "water_areas": 12,
            "ruins": 12,
            "radioactive_zones": 4,
        },
    },
    {
        "id": "starport-omega-deadzone",
        "name": "Starport Omega Deadzone",
        "tagline": "Cratered shuttle aprons and half-melted launch gantries rumored to hide starship salvage.",
        "vibe": "Extreme Ancient relics, scorched shuttle pods, and fierce Archivist expeditions.",
        "difficulty": "Deadzone",
        "primary_biome": "desert",
        "scene_image": "/assets/images/scenes/sector-starport-omega.webp",
        "rad_range": (8, 14),
        "terrain_weights": {
            "clear": 12,
            "forest": 4,
            "mountains": 10,
            "desert": 28,
            "water_areas": 4,
            "ruins": 24,
            "radioactive_zones": 18,
        },
    },
)

SECTOR_NAMES_ALL: tuple[str, ...] = tuple(str(s["name"]) for s in SECTOR_ATLAS)


def get_sector_profile(sector_name: str | None) -> dict[str, Any]:
    """Return the canonical Sector Atlas profile matching ``sector_name`` (or Sector 7 fallback)."""
    needle = str(sector_name or "").strip().lower()
    for entry in SECTOR_ATLAS:
        if entry["name"].lower() == needle or entry["id"].lower() == needle:
            return copy.deepcopy(entry)
    return copy.deepcopy(SECTOR_ATLAS[0])

TERRAIN_LANDMARKS: dict[str, tuple[tuple[str, str], ...]] = {
    "clear": (
        ("Highway 94 Duralloy Overpass", "Weathered air-cushion piers marching straight across bronze mutant prairie."),
        ("The Tilted Billboard Mile", "Faded pre-Collapse enamel towers leaning over wild amber clover."),
        ("Whispering Pylon Flats", "Hollow power towers humming softly whenever the wasteland wind shifts."),
        ("Sun-Bleached Milepost 112", "An unbroken duralloy roadbed favored by nomad caravans and mutant scouts."),
        ("Clover & Slag Meadow", "Thick bronze grass thriving atop half-buried transport chassis."),
        ("Old Transit Rest Area", "Crumbling concrete pavilions overlooking unobstructed prairie sightlines."),
        ("The Windmill Crossroads", "Three bent survey markers where frontier bands leave chalk trail signs."),
        ("Sunken Culvert Plains", "Dry drainage arches echoing with distant bird calls and shifting dust."),
        ("Rust-Ribbon Prairie", "Parallel iron ribbons of an ancient freight line swallowed by wildflowers."),
        ("Gopher-King Downs", "Rolling grassy mounds riddled with burrows and glinting plastic shards."),
        ("Watchfire Ridgeway", "Open turf bearing the blackened rings of a hundred scout campfires."),
        ("Sky-Mirror Meadow", "Flat turf dotted with shattered solar collector panels catching the glare."),
    ),
    "forest": (
        ("Iron-Bark Cathedral", "Colossal mutated oaks whose steel-hard roots crack buried transit plazas."),
        ("Spore-Lantern Thicket", "Drifting golden pollen halos drift beneath mossy emerald boughs."),
        ("The Overgrown Parking Deck", "Five tiers of vines and weeping fig trees erupting from buckled concrete."),
        ("Crimson Vine Hollow", "Tangled scarlet creepers wrapping rusted hover-car husks like cocoons."),
        ("Whispering Cedar Verge", "Dense needle canopy vibrating with strange mutant cicada harmonies."),
        ("Luminous Moss Glade", "Soft green phosphorescence clings to every fallen girder and stone."),
        ("Choked Botanical Dome", "Shattered greenhouse ribs spilling exotic mutated flora across the trail."),
        ("Root-Split Boulevard", "Once a six-lane avenue, now a shadowy canyon of towering timber."),
        ("Bramble-Tooth Ravine", "Razor-thorned hedges hiding ancient storm drains and beast dens."),
        ("Amber Sap Copse", "Resinous mutant pines weeping fragrant, sticky golden nodules."),
        ("The Hanging Monorail Grove", "Suspended train cars cradled high in the forks of ancient elms."),
        ("Singing Canopy Trail", "Hollow bamboo-like stalks whistling eerie chords in the forest breeze."),
    ),
    "mountains": (
        ("Shattered Antenna Peak", "Twisted pre-Cataclysm microwave dishes jutting above wind-scoured scree."),
        ("Collapsed Tunnel Mouth 9", "Blast-sealed duralloy highway bores disappearing beneath granite cliffs."),
        ("Basalt Switchback Pass", "Narrow goat-track ledges overlooking mist-choked gorges below."),
        ("Rusted Cableway Crags", "Dangling steel tram gondolas creaking high above jagged slate."),
        ("Echoing Quarry Rim", "Stepped stone terraces littered with weathered mining rigs."),
        ("Iron-Vein Escarpment", "Red-streaked cliffs that pull magnetic compass needles off true north."),
        ("Observatory Ruin Saddle", "A cracked telescope dome staring blindly at the 2471 sky."),
        ("Eagle-Mutant Eyrie", "Wind-carved spires bleached white and littered with strange bones."),
        ("The Split Dam Gorge", "Towering concrete buttresses cracked clean in half during the Great Disaster."),
        ("Fog-Horn Ridge", "Stone chimneys that moan like an Ancient siren when updrafts rise."),
        ("Shale-Slide Overlook", "Treacherous loose slate giving a sweeping view of distant craters."),
        ("Bunker-Vent Highlands", "Half-buried exhaust grates still breathing stale, dry subterranean air."),
    ),
    "desert": (
        ("Vitrified Glass Dunes", "Rippling ridges of fused sand that chime faintly like broken bottles underfoot."),
        ("Alkali Mirage Flats", "Blinding salt crust where distant ruins shimmer like floating islands."),
        ("Downed Hover-Convoy Wash", "Sun-warped alloy transport hulls wedged into a dry red arroyo."),
        ("Scorched Mesa Corridor", "Stratified rust-red buttes channeling furnace-hot afternoon gusts."),
        ("The Bone-Dry Cistern", "A cracked municipal water sphere standing lonely over thorns and grit."),
        ("Solar Array Graveyard", "Acres of sandblasted mirror frames angled toward a dead central tower."),
        ("Red-Dust Canyon", "Stinging ochre grit drifting past ancient concrete bunker foundations."),
        ("Cinder-Pan Salt Basin", "Cracked hexagon clay flats bleached stark white under the glare."),
        ("Scorpion-Glass Arroyo", "Glittering black slag pebbles tumbled down a dry flash-flood channel."),
        ("Nomad Cairn Flats", "Stacked chrome bumper totems warning travelers of hidden sinkholes."),
        ("Sun-Bleached Highway Stub", "A sheared concrete ramp leaping dramatically out over empty sand."),
        ("The Copper Wind-Pipes", "Exposed geothermal conduits humming with dry desert wind."),
    ),
    "water_areas": (
        ("Sunken Barge Lagoon", "Half-submerged rusting freight hulls forming mossy islands in dark water."),
        ("Collapsed Bridge Piers", "Moss-bearded highway pilings splitting slow, iridescent river currents."),
        ("Cypress Bayou Causeway", "Slick stone embankments snaking past reed-choked brackish pools."),
        ("Flooded Marina Slips", "Tilted concrete jetties poking through lily mats and hovering marsh flies."),
        ("Old Lockhouse Spillway", "Groaning rusted sluice gates leaking frothy emerald-tinted run-off."),
        ("Misty Levee Bend", "Fog-draped earthen dikes overlooking sunken ancient power pylons."),
        ("Algae-Glow Backwater", "Sluggish channels rippling with strange faint luminescence after dusk."),
        ("The Drowned Causeway", "Ankle-deep roadbed crossing reed beds humming with amphibious croaks."),
        ("Tangled Mangrove Ruins", "Waterlogged storefronts gripped tight by gnarled estuarine roots."),
        ("Oil-Sheen Slough", "Rainbow-streaked shallows reflecting tumbled warehouse silhouettes."),
        ("Sunken Ferry Landing", "Barnacle-crusted boarding ramps leading into murky, silent water."),
        ("Heron-Mutant Shallows", "Wide sandy shoals patrolled by tall, sharp-beaked wading beasts."),
    ),
    "ruins": (
        ("The Weeping Monorail Arcade", "Moss-draped transit spans arching over shattered marble plazas."),
        ("Hollow Civic Concourse", "Gutted glass skyscrapers leaning against one another like weary giants."),
        ("Shattered Geodesic Mall", "Collapsed dome ribs framing sunbeams and drifted dust mounds."),
        ("Duralloy Tower Plaza", "Intact alloy lobby columns etched with unreadable Shadow Years graffiti."),
        ("Collapsed Transit Hub 14", "Sunken escalators descending into cool, echoing subway vaults."),
        ("The Rust-Clock Square", "A halted civic spire frozen permanently at the hour of the Apocalypse."),
        ("Pre-Collapse Library Shell", "Wind-scoured reading halls littered with petrified data-microfilm."),
        ("Overpass Canyon", "Stacked cloverleaf ramps casting deep purple shadows across cracked asphalt."),
        ("Skeletal Hospital Wing", "Shattered tiled corridors still smelling faintly of ancient antiseptic."),
        ("The Archive Courtyard", "Tumbled bronze statuary ringed by sealed duralloy shutter doors."),
        ("Mercantile Tower Ruins", "Hollow display galleries picked over by generations of hopeful scavengers."),
        ("The Broken Dome Exchange", "Echoing rotunda where pigeons and strange winged mutants nest aloft."),
    ),
    "radioactive_zones": (
        ("Green-Glass Trinitite Basin", "Fused emerald blast glass crackling softly beneath boots."),
        ("Cherenkov Mist Pit", "A sunken crater breathing faint blue-green haze and sharp copper air."),
        ("Slag-Rib Impact Zone", "Warped girder skeletons glowing eerily in the shadowless fallout gloom."),
        ("Isotope Drum Yard", "Split yellow-and-black containment barrels bleeding dry ash drifts."),
        ("The Blistered Apron", "Bubbled concrete tarmac radiating silent static that lifts every hair."),
        ("Ghost-Shadow Wall", "Standing blast masonry etched with eerie silhouettes from 2322."),
        ("Dead-Static Hollow", "A sterile ash bowl devoid of birdsong where Geiger needles chatter madly."),
        ("Fused Reactor Culvert", "Melted ceramic cooling rings half-buried in pale chalky fallout."),
        ("The Radiant Scar", "A long vitrified trench revered from afar by wandering Radioactivists."),
        ("Warm-Ash Fissure", "Blackened cracks in fused stone venting dry, acrid metallic vapor."),
        ("Taboo Marker Perimeter", "Weathered skull-and-trefoil warning posts leaning over dead grey weeds."),
        ("Pale-Glow Crater Rim", "Jagged glassy lip overlooking the heart of an ancient fusion strike."),
    ),
}


# ---------------------------------------------------------------------------
# 3. Dynamic 2471 AD Wasteland Weather System
# ---------------------------------------------------------------------------

WEATHER_CONDITIONS: tuple[dict[str, Any], ...] = (
    {
        "id": "clear_sky",
        "label": "Clear Fallout Sky",
        "glyph": "☀",
        "atmosphere": "Pale amber sunlight cuts cleanly across the ruins; visibility stretches to the distant ridges.",
        "hint": "Ideal scouting visibility across open terrain.",
        "modifiers": {"evade_mod": 0, "stage_override_mod": 0, "ambush_delta": 0.0, "shelter_advised": False},
    },
    {
        "id": "dust_squall",
        "label": "Amber Dust Squall",
        "glyph": "≈",
        "atmosphere": "Hot gusts whip fine ochre grit across weathered steel, softening footsteps and silhouettes.",
        "hint": "Blowing grit grants +1 on DX Evasion rolls.",
        "modifiers": {"evade_mod": 1, "stage_override_mod": 0, "ambush_delta": 0.0, "shelter_advised": False},
    },
    {
        "id": "spore_drift",
        "label": "Mutant Spore Drift",
        "glyph": "✦",
        "atmosphere": "Luminous golden pollen and weird drifting spores float lazily through the heavy air.",
        "hint": "Mutant flora and beasts stir restlessly across the sector.",
        "modifiers": {"evade_mod": 0, "stage_override_mod": 0, "ambush_delta": 0.03, "shelter_advised": False},
    },
    {
        "id": "acid_drizzle",
        "label": "Stinging Acid Drizzle",
        "glyph": "☂",
        "atmosphere": "A thin coppery rain hisses softly against alloy armor and leaves pitted droplets on stone.",
        "hint": "Shelter at Haven Outpost or camp cover keeps spirits steady (-1 wild camp HP).",
        "modifiers": {"evade_mod": 0, "stage_override_mod": 0, "ambush_delta": -0.02, "camp_heal_mod": -1, "shelter_advised": True},
    },
    {
        "id": "ion_static",
        "label": "Ion Static Storm",
        "glyph": "⚡",
        "atmosphere": "High-altitude static crackles in bruised green clouds, making Ancient tech hum faintly.",
        "hint": "Charged relays grant +1 on Robot Stage Overrides & stir Companion chatter.",
        "modifiers": {"evade_mod": 0, "stage_override_mod": 1, "ambush_delta": 0.0, "shelter_advised": False},
    },
    {
        "id": "phosphor_fog",
        "label": "Phosphorescent Fog",
        "glyph": "☁",
        "atmosphere": "Eerie pale-emerald mist curls around shattered girders, lending every shadow an uncanny glow.",
        "hint": "Dense mist raises wild ambush odds (+8%) — keep Companion sensors sweeping.",
        "modifiers": {"evade_mod": 0, "stage_override_mod": 0, "ambush_delta": 0.08, "shelter_advised": False},
    },
)


def get_weather_modifiers(weather: dict[str, Any] | None) -> dict[str, Any]:
    """Return active mechanical weather modifiers for expedition checks."""
    default = {"evade_mod": 0, "stage_override_mod": 0, "ambush_delta": 0.0, "shelter_advised": False}
    if not isinstance(weather, dict):
        return default
    if isinstance(weather.get("modifiers"), dict):
        return {**default, **weather["modifiers"]}
    w_id = str(weather.get("id") or "").strip().lower()
    for entry in WEATHER_CONDITIONS:
        if entry["id"] == w_id:
            return {**default, **entry["modifiers"]}
    return default


def roll_sector_weather(
    terrain: str = "clear",
    watch: int = 1,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Deterministically roll atmospheric 2471 wasteland weather biased by terrain & watch."""
    gen = rng if rng is not None else random.Random()
    weights: dict[str, int] = {
        "clear_sky": 34,
        "dust_squall": 16,
        "spore_drift": 14,
        "acid_drizzle": 12,
        "ion_static": 12,
        "phosphor_fog": 12,
    }
    if terrain == "desert":
        weights["dust_squall"] += 26
    elif terrain == "forest":
        weights["spore_drift"] += 24
    elif terrain == "water_areas":
        weights["phosphor_fog"] += 24
    elif terrain == "radioactive_zones":
        weights["ion_static"] += 22
        weights["acid_drizzle"] += 14
    elif terrain == "ruins":
        weights["ion_static"] += 10
        weights["phosphor_fog"] += 10
    if int(watch) in (1, 5, 6):
        weights["phosphor_fog"] += 12

    total = sum(weights.values())
    roll = gen.randint(1, total)
    cursor = 0
    chosen_id = "clear_sky"
    for w_id, weight in weights.items():
        cursor += weight
        if roll <= cursor:
            chosen_id = w_id
            break
    for entry in WEATHER_CONDITIONS:
        if entry["id"] == chosen_id:
            return copy.deepcopy(entry)
    return copy.deepcopy(WEATHER_CONDITIONS[0])


# ---------------------------------------------------------------------------
# 4. World Eras & 24 Collectible Ancient Data-Slates (1978 Lore Codex)
# ---------------------------------------------------------------------------

WORLD_ERAS: tuple[dict[str, str], ...] = (
    {
        "id": "golden-age",
        "era": "Early 24th Century",
        "title": "The Golden Age of the Ancients",
        "summary": (
            "Humanity, the tool-making animal, healed the ravaged Earth, conquered disease, built duralloy "
            "super-highways and automated Mech-Lands, and launched ships toward the stars."
        ),
        "scene_image": "/assets/images/scenes/poi-mech-land.webp",
    },
    {
        "id": "shadow-years",
        "era": "2309 – 2322",
        "title": "The Shadow Years",
        "summary": (
            "With survival conquered, ideological factions such as the League of Free Men and the Autonomists "
            "descended into bombings, assassinations, and secret wars that hollowed out world governments."
        ),
        "scene_image": "/assets/images/scenes/terrain-ruins.webp",
    },
    {
        "id": "apocalypse-2322",
        "era": "April 17, 2322",
        "title": "The Apocalypse & The Great Disaster",
        "summary": (
            "A mysterious group called The Apocalypse annihilated every capital city on Earth on April 17th. "
            "Weeks later, when surviving factions struck their hidden base, they retaliated with world-shattering "
            "weapons. Oceans boiled, continents buckled, and skies burned."
        ),
        "scene_image": "/assets/images/scenes/terrain-radioactive_zones.webp",
    },
    {
        "id": "black-years",
        "era": "2322 – 2450s",
        "title": "The Black Years & Mutation",
        "summary": (
            "Strange unleashed energies reshaped every living thing. Humanity survived as Pure Strain Humans "
            "and mutated Humanoids beside intelligent beasts and sentient plants, developing bizarre physical "
            "forms and latent psionic powers while the past faded into myth."
        ),
        "scene_image": "/assets/images/scenes/terrain-forest.webp",
    },
    {
        "id": "world-2471",
        "era": "2471 AD (Present Day)",
        "title": "Life Among the Ruins",
        "summary": (
            "Scattered villages, nomadic tribes, rare river cities beside Mech-Lands, and 13 secretive Cryptic "
            "Alliances vie over the Death Lands and Tombs of the Ancients. Explorers who hold the tools hold the future."
        ),
        "scene_image": "/assets/images/scenes/poi-settlement.webp",
    },
)

STARTER_LORE_IDS: tuple[str, ...] = (
    "slate-golden-age",
    "slate-apocalypse-2322",
    "slate-life-in-2471",
)

LORE_CODEX: tuple[dict[str, Any], ...] = (
    {
        "id": "slate-golden-age",
        "code": "CHRONICLE 01",
        "title": "Memory of the Golden Age",
        "era": "Early 24th Century",
        "category": "history",
        "terrains": ["clear", "ruins"],
        "starter": True,
        "hint": "Common wasteland oral history known in every village.",
        "excerpt": (
            "Elders tell around cookfires that the Ancients flew without wings, tilled fields with silver "
            "metal servants, and built roads of duralloy so tough that even a century of fires could not melt them."
        ),
    },
    {
        "id": "slate-apocalypse-2322",
        "code": "CHRONICLE 02",
        "title": "The Day the Capitals Burned (April 17, 2322)",
        "era": "2322",
        "category": "history",
        "terrains": ["radioactive_zones", "ruins"],
        "starter": True,
        "hint": "Common wasteland oral history passed down since the Black Years.",
        "excerpt": (
            "On the seventeenth day of April, a cabal calling itself The Apocalypse demanded obedience from a "
            "fractured world. When ignored, every great capital vanished in white fire — and the retaliatory war "
            "that followed tore open the sky forever."
        ),
    },
    {
        "id": "slate-life-in-2471",
        "code": "CHRONICLE 03",
        "title": "Villages, Tribes, and the Domar Coin",
        "era": "2471 AD",
        "category": "culture",
        "terrains": ["clear", "forest"],
        "starter": True,
        "hint": "Common frontier traveler knowledge from Haven Outpost.",
        "excerpt": (
            "Most folk cling to palisaded villages of fifty to five hundred souls, trading in stamped domars "
            "where one gleaming gold piece buys five domars. Crossbows rule the walls, while any working Ancient "
            "Artifact makes its bearer a chieftain or a target."
        ),
    },
    {
        "id": "slate-shadow-years-dispatch",
        "code": "DATA-SLATE 04",
        "title": "Intercepted Shadow Years Dispatch (2316)",
        "era": "Shadow Years (2309–2322)",
        "category": "ancient_log",
        "terrains": ["ruins", "mountains"],
        "starter": False,
        "hint": "Found in shattered Ancient ruins, civic terminals, or mountain bunkers.",
        "excerpt": (
            "[ENCRYPTED WIRE · 2316-09-04]: 'Cell bombers from the Autonomists hit Sector Transit Hub 4 at dawn. "
            "League of Free Men promises reprisal before midnight. Civic security orders emergency duralloy shutters "
            "locked across all sub-basements until further notice.'"
        ),
    },
    {
        "id": "slate-mech-land-directive",
        "code": "DATA-SLATE 05",
        "title": "Mech-Land Maintenance Directive #408",
        "era": "Golden Age",
        "category": "ancient_log",
        "terrains": ["clear", "forest"],
        "starter": False,
        "hint": "Recovered near automated Mech-Land farms or rural prairie relics.",
        "excerpt": (
            "[AGRI-CORE LOG]: 'Harvester units 01 through 24 remain operational on broadcast power. Canned nutrient "
            "yield exceeds quota by 14%. NOTICE: Local humanoids lacking valid Stage I.D. badges continue attempting "
            "to climb Perimeter Fence B. Increase non-lethal warning sirens.'"
        ),
    },
    {
        "id": "slate-duralloy-charter",
        "code": "DATA-SLATE 06",
        "title": "Duralloy Super-Highway Charter",
        "era": "Golden Age",
        "category": "ancient_log",
        "terrains": ["clear", "desert"],
        "starter": False,
        "hint": "Found along broken duralloy highway overpasses and desert convoys.",
        "excerpt": (
            "[TRANSIT AUTHORITY SPEC]: 'Air-cushion lanes rated for 240 KPH hover-freight. Forged from Grade-9 "
            "duralloy polymer-steel to resist seismic shear and thermal shock. In the event of civil unrest, "
            "sealed convoy pods lock automatically for 100 years.'"
        ),
    },
    {
        "id": "slate-spaceport-bay-9",
        "code": "DATA-SLATE 07",
        "title": "Spaceport Telemetry: Launch Bay 9",
        "era": "April 17, 2322",
        "category": "ancient_log",
        "terrains": ["desert", "radioactive_zones", "ruins"],
        "starter": False,
        "hint": "Salvaged from crashed shuttle pods, spaceport deadzones, or Ancient Vaults.",
        "excerpt": (
            "[FLIGHT RECORDER · FINAL 14 SECONDS]: 'Orbital clearance denied — high-yield fusion blooms reported "
            "over every coastal launchpad. Auxiliary shuttle pod jettisoned over inland sector. Star-drive core "
            "status: UNKNOWN. May whoever finds this reach the stars again.'"
        ),
    },
    {
        "id": "slate-tomb-security",
        "code": "DATA-SLATE 08",
        "title": "Fortification Alert: Depowered, Active, Manned",
        "era": "2471 AD",
        "category": "field_guide",
        "terrains": ["ruins", "mountains"],
        "starter": False,
        "hint": "Learned from veteran Vault scouts, Haven elders, or military ruin caches.",
        "excerpt": (
            "Old-hand scavengers judge every Ancient bunker by three words: Depowered means picked clean; "
            "Active means blind turrets and defense borgs still running 150-year-old kill orders; Manned means "
            "someone — Ancient sleeper, Think Tank, or Restorationist — is watching you through the cameras."
        ),
    },
    {
        "id": "slate-radioactive-taboo",
        "code": "DATA-SLATE 09",
        "title": "The Taboo of the Fusion Deserts",
        "era": "2471 AD",
        "category": "field_guide",
        "terrains": ["desert", "radioactive_zones"],
        "starter": False,
        "hint": "Uncovered across alkali deserts and glowing Deathland craters.",
        "excerpt": (
            "The great glass deserts were never made by sun alone. Fusion blasts scorched them clean, leaving "
            "unseen poison that boils blood or births wild mutations seven days later. Yet bold scavengers still "
            "creep inward, because whatever the Ancients nuked was worth hiding."
        ),
    },
    {
        "id": "slate-stage-id-protocol",
        "code": "DATA-SLATE 10",
        "title": "Five-Stage Robotic Clearance Manual",
        "era": "Golden Age",
        "category": "ancient_log",
        "terrains": ["ruins", "mountains", "clear"],
        "starter": False,
        "hint": "Extracted from Ancient security terminals, robots, or Vault consoles.",
        "excerpt": (
            "[ROBOTIC GOVERNANCE PROTOCOL]: 'Stage I: Civilian Utility. Stage II: Ecology & Cargo. Stage III: "
            "Medical & Engineering. Stage IV: Armed Security & Defense. Stage V: Military Warbots & Think Tanks. "
            "Pure Strain Human biometric signatures retain legacy recognition across lower automated tiers.'"
        ),
    },
    {
        "id": "slate-apocalypse-rumor",
        "code": "DATA-SLATE 11",
        "title": "Whispers of the Hidden Base of The Apocalypse",
        "era": "2471 AD",
        "category": "mystery",
        "terrains": ["mountains", "radioactive_zones", "ruins"],
        "starter": False,
        "hint": "Whispered in Cryptic Alliance outposts or hidden deep inside Ancient Vaults.",
        "excerpt": (
            "Every faction hunts one rumor above all others: somewhere beneath fused mountains or drowned reefs, "
            "the original citadel of The Apocalypse still sleeps on atomic power — holding intact star-charts, "
            "mind-engines, and the weapons that ended the 24th Century."
        ),
    },
    {
        "id": "slate-mutation-awakening",
        "code": "DATA-SLATE 12",
        "title": "Medical Log: Seven-Day Mutagenic Latency",
        "era": "Black Years",
        "category": "field_guide",
        "terrains": ["radioactive_zones", "water_areas", "forest"],
        "starter": False,
        "hint": "Recovered in Ancient medical bunkers or radioactive triage clinics.",
        "excerpt": (
            "[CLINIC ARCHIVE · DR. V. KERR]: 'Survivors exposed to sub-lethal gamma pulses rarely change at once. "
            "Cellular rewriting peaks precisely seven days post-exposure — manifesting everything from chitinous "
            "carapaces to telepathic resonance. Rejuv-Chambers purge acute trauma before defects calcify.'"
        ),
    },
    {
        "id": "slate-brotherhood-creed",
        "code": "DOSSIER 13",
        "title": "Cryptic Dossier: The Brotherhood of Thought",
        "era": "2471 AD",
        "category": "alliance",
        "terrains": ["forest", "mountains"],
        "starter": False,
        "hint": "Unlocked by meeting the Brotherhood of Thought or hearing forest rumors.",
        "excerpt": (
            "Founded by a Shadow Years biochemist who proved mutated minds rival humanity's finest, the Brotherhood "
            "travels in symbolic trios — one human, one humanoid, one mutated animal. Watch for a casual finger "
            "tracing the infinity mark across the brow."
        ),
    },
    {
        "id": "slate-seekers-vow",
        "code": "DOSSIER 14",
        "title": "Cryptic Dossier: The Seekers' Tech Purge",
        "era": "2471 AD",
        "category": "alliance",
        "terrains": ["clear", "ruins"],
        "starter": False,
        "hint": "Unlocked by crossing paths with the Seekers or village traders.",
        "excerpt": (
            "Flush with domars and burning with hatred for the machines that broke the Earth, Seekers shade their "
            "eyes with both hands to greet kin. Never wave a glowing blaster in their camp unless you want your "
            "salvage smashed on an anvil."
        ),
    },
    {
        "id": "slate-purists-irony",
        "code": "DOSSIER 15",
        "title": "Cryptic Dossier: Knights of Genetic Purity",
        "era": "2471 AD",
        "category": "alliance",
        "terrains": ["clear", "desert"],
        "starter": False,
        "hint": "Unlocked by encountering the Purists or Haven frontier rumors.",
        "excerpt": (
            "Wearing stark red squares over horse-mounted armor and carrying lances alongside stolen energy rifles, "
            "the Purists swear death to every mutated humanoid — yet absurdly overlook mutated animals and sentient "
            "plants standing right beside them."
        ),
    },
    {
        "id": "slate-red-death-warning",
        "code": "DOSSIER 16",
        "title": "Cryptic Dossier: Friends of Entropy (Red Death)",
        "era": "2471 AD",
        "category": "alliance",
        "terrains": ["ruins", "desert", "radioactive_zones"],
        "starter": False,
        "hint": "Unlocked by surviving a Red Death encounter or reading warning cairns.",
        "excerpt": (
            "If a cloaked stranger wipes a dagger clean on a crimson rag and drives the blade straight through "
            "the cloth, draw steel at once. The Red Death seeks the end of all living breath and every ticking "
            "machine — sparing not even the wandering Healers."
        ),
    },
    {
        "id": "slate-ranks-napoleon",
        "code": "DOSSIER 17",
        "title": "Cryptic Dossier: The Ranks of the Fit",
        "era": "2471 AD",
        "category": "alliance",
        "terrains": ["forest", "mountains", "clear"],
        "starter": False,
        "hint": "Unlocked by encountering the Ranks of the Fit or inspecting ruined libraries.",
        "excerpt": (
            "Founded by an enormous mutated bear who devoured weathered biographies of Napoleon Bonaparte and "
            "Animal Farm, this martial empire marches under a Tricolor gammadion banner — armed with crossbows, "
            "spears, and coveted heavy Ancient ordnance."
        ),
    },
    {
        "id": "slate-followers-voice",
        "code": "DOSSIER 18",
        "title": "Cryptic Dossier: Followers of the Voice",
        "era": "2471 AD",
        "category": "alliance",
        "terrains": ["ruins", "mountains", "desert"],
        "starter": False,
        "hint": "Unlocked near Ancient Think-Tank terminals or Followers of the Voice shrines.",
        "excerpt": (
            "To the Followers, every humming mainframe is a divine oracle that shaped the heavens. Bring a live "
            "Companion Robot into their sanctuary and watch battle-hardened zealots bow in tearful reverence."
        ),
    },
    {
        "id": "slate-archivists-temples",
        "code": "DOSSIER 19",
        "title": "Cryptic Dossier: The Archivists' Statues",
        "era": "2471 AD",
        "category": "alliance",
        "terrains": ["mountains", "ruins"],
        "starter": False,
        "hint": "Unlocked by trading with The Archivists or exploring mountain caves.",
        "excerpt": (
            "Deep beneath karst caverns, small sharp-eyed humanoids polish toaster ovens and plasma rifles alike "
            "as holy relics, mounting deactivated security robots as silent metal idols along their altar walls."
        ),
    },
    {
        "id": "slate-radioactivists-glory",
        "code": "DOSSIER 20",
        "title": "Cryptic Dossier: Pilgrims of the Radiant Glory",
        "era": "2471 AD",
        "category": "alliance",
        "terrains": ["radioactive_zones", "desert"],
        "starter": False,
        "hint": "Unlocked inside glowing Deathland craters or Radioactivist camps.",
        "excerpt": (
            "No acolyte joins the Radioactivists until surviving seven full days camped inside a hot blast zone. "
            "They sing hymns to the Radiant Divine Glory and treat radiation-resistant travelers as living saints."
        ),
    },
    {
        "id": "slate-created-infiltration",
        "code": "DOSSIER 21",
        "title": "Cryptic Dossier: The Created Among Us",
        "era": "2471 AD",
        "category": "alliance",
        "terrains": ["ruins", "clear", "water_areas"],
        "starter": False,
        "hint": "Unlocked by unmasking an android impostor or investigating settlement whispers.",
        "excerpt": (
            "Synthetic flesh sweats neither salt nor fear. Members of The Created walk through human villages as "
            "quiet peddlers and clerks, siphoning Ancient power cells toward a future ruled solely by machine-born minds."
        ),
    },
    {
        "id": "slate-healers-oath",
        "code": "DOSSIER 22",
        "title": "Cryptic Dossier: The Wandering Healers",
        "era": "2471 AD",
        "category": "alliance",
        "terrains": ["clear", "forest", "water_areas"],
        "starter": False,
        "hint": "Unlocked by accepting aid from the Healers or speaking with Haven medics.",
        "excerpt": (
            "Born from a single tireless medic during the Shadow Years, the Healers hold no fortress and bar no "
            "species from their bandages. Even wild mutant predators grow strangely calm beside their lantern smoke."
        ),
    },
    {
        "id": "slate-curiosity-value",
        "code": "FIELD NOTE 23",
        "title": "Old Rustjaw's Guide to Pre-Collapse Oddities",
        "era": "2471 AD",
        "category": "culture",
        "terrains": ["ruins", "clear", "water_areas"],
        "starter": False,
        "hint": "Learned by selling weird 1978 salvage curiosities at Haven Outpost.",
        "excerpt": (
            "'Never toss a brass horn, a shiny box labeled Microwave, or a chairman's nameplate! Village chiefs "
            "pay heavy domars for ceremonial Ancients-ware — and Archivists will trade half their purse for a "
            "pristine pencil sharpener.'"
        ),
    },
    {
        "id": "slate-vault-echoes",
        "code": "VAULT LOG 24",
        "title": "Archive Seal: The Pioneers Who End the Black Years",
        "era": "2471 AD",
        "category": "mystery",
        "terrains": ["ruins", "mountains", "radioactive_zones"],
        "starter": False,
        "hint": "Unlocked upon breaching an Ancient Vault Spire.",
        "excerpt": (
            "Beyond the village stockades lie radiation, rogue machines, and bizarre beasts — yet every Vault "
            "opened and every ruin charted pulls humanity, humanoids, and mutant kin one league closer to ending "
            "the Black Years forever."
        ),
    },
)

LORE_BY_ID: dict[str, dict[str, Any]] = {entry["id"]: entry for entry in LORE_CODEX}


def get_unlocked_lore_ids(character: CharacterSheet | None) -> list[str]:
    """Return all unlocked lore IDs (always including starter common wasteland lore)."""
    seen: list[str] = list(STARTER_LORE_IDS)
    if character is not None:
        for lid in character.discovered_lore:
            if lid in LORE_BY_ID and lid not in seen:
                seen.append(lid)
    return seen


def discover_lore_entry(
    character: CharacterSheet,
    *,
    lore_id: str | None = None,
    terrain: str | None = None,
    category: str | None = None,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any] | None, int, CharacterSheet]:
    """Unlock a new Ancient Data-Slate / Lore Fragment on the explorer (+25 XP if new)."""
    gen = rng if rng is not None else random.Random()
    unlocked = set(get_unlocked_lore_ids(character))

    picked: dict[str, Any] | None = None
    if lore_id and lore_id in LORE_BY_ID and lore_id not in unlocked:
        picked = LORE_BY_ID[lore_id]
    elif not lore_id:
        candidates = [entry for entry in LORE_CODEX if entry["id"] not in unlocked]
        if category:
            cat_pool = [e for e in candidates if e["category"] == category]
            if cat_pool:
                candidates = cat_pool
        if terrain:
            terr_pool = [e for e in candidates if terrain in e.get("terrains", [])]
            if terr_pool:
                candidates = terr_pool
        if candidates:
            picked = gen.choice(candidates)

    if picked is None:
        return None, 0, character.model_copy(deep=True)

    new_lore_list = list(character.discovered_lore)
    if picked["id"] not in new_lore_list:
        new_lore_list.append(picked["id"])
    working = character.model_copy(deep=True, update={"discovered_lore": new_lore_list})
    xp_res, working = award_experience(working, 25, reason=f"Discovered lore: {picked['title']}")
    working = refresh_explorer_titles(working)
    return dict(picked), int(xp_res["xp_awarded"]), working


# ---------------------------------------------------------------------------
# 5. Cryptic Alliances: Faction Standing, Envoys, & 1978 Trait Modifiers
# ---------------------------------------------------------------------------

ALLIANCE_FLAVOR_PROFILES: dict[str, dict[str, Any]] = {
    "brotherhood-of-thought": {
        "emblem": "∞",
        "envoy_names": ("Brother Vael", "Trio-Speaker Lin", "Scholar Corvus"),
        "lore_id": "slate-brotherhood-creed",
        "greeting_friendly": "Three silhouettes — human, mutant, and furred scout — step out smiling, tracing an infinity loop across their brows. 'All minds share one wasteland, traveler.'",
        "greeting_cautious": "A mixed trio watches from the ridge, hands steady but unraised. 'Show us peace, wanderer, and our fire is yours.'",
        "greeting_hostile": "The Brotherhood envoy frowns sharply. 'Word of your violence reached our villages ahead of you. Speak fast.'",
    },
    "seekers": {
        "emblem": "☉",
        "envoy_names": ("Warden Hal", "Seeker Maren", "Anvil-Keeper Orin"),
        "lore_id": "slate-seekers-vow",
        "greeting_friendly": "Shading their eyes with both hands toward the horizon, the Seekers nod with warm purses full of domars. 'Clean steel and honest flesh — good to see.'",
        "greeting_cautious": "Seekers eye your pack suspiciously, fingers tapping wooden crossbow stocks. 'No humming Ancient poison in that satchel, we hope?'",
        "greeting_hostile": "A Seeker captain spits in the dust, pointing straight at your gear. 'Accursed Ancient metal! That junk burned the world once — drop it or fight!'",
    },
    "knights-of-genetic-purity": {
        "emblem": "■",
        "envoy_names": ("Sir Aldric of the Red Square", "Dame Cassia", "Lancer Vance"),
        "lore_id": "slate-purists-irony",
        "greeting_friendly": "Mounted riders emblazoned with crisp red squares raise their lances in salute. 'True-born Pure Strain kin! The wasteland still remembers nobility.'",
        "greeting_cautious": "Armored Purists rein their mounts tight, squinting down from the saddle. 'State your bloodline and your errand on this road.'",
        "greeting_hostile": "Red-square knights snap visors shut and level gleaming lances! 'Mutant abomination! By the Red Square, your tainted trail ends here!'",
    },
    "friends-of-entropy": {
        "emblem": "†",
        "envoy_names": ("Ash-Preacher Krell", "Red-Blade Vex", "Hollow Sister Nyx"),
        "lore_id": "slate-red-death-warning",
        "greeting_friendly": "Even in quiet parley, the Red Death cultist's smile is chill as winter ash. 'Entropy claims all engines eventually, traveler... perhaps yours last.'",
        "greeting_cautious": "A figure in soot-stained rags wipes a dagger across crimson cloth and pierces it cleanly. 'Why delay the quiet end?'",
        "greeting_hostile": "Fanatics of the Red Death shriek as they thrust blades through crimson rags! 'Smash the metal! Snuff the breath! All returns to ash!'",
    },
    "the-iron-society": {
        "emblem": "⚒",
        "envoy_names": ("Commander Rusk", "Iron-Seer Tessa", "Vanguard Krag"),
        "lore_id": "slate-shadow-years-dispatch",
        "greeting_friendly": "Mutant veterans clad in scorched plate flash jagged grins. 'The mutated inherit 2471! Share steel and rumor with kin.'",
        "greeting_cautious": "Hard-eyed Iron Society patrols fan out with scavenged blasters raised. 'No Pure Strain spies cross our ruins unchecked.'",
        "greeting_hostile": "Iron Society troopers snap energy cells hot! 'A Pure Strain relic of the Ancients who broke this Earth — take them down!'",
    },
    "zoopremisists": {
        "emblem": "🐾",
        "envoy_names": ("Fang-Commissar Brakk", "Whisper-Lynx Sira", "Mind-Hound Garr"),
        "lore_id": "slate-ranks-napoleon",
        "greeting_friendly": "A quiet telepathic chime brushes your thoughts as sleek mutant beasts step into view. 'Kin of fang and fur — the new age belongs to us.'",
        "greeting_cautious": "Alert mutant-beast agents circle silently, psychic whispers testing your intentions.",
        "greeting_hostile": "An icy telepathic spike hammers your temples! 'Two-legged oppressor! The secret police mark your scent!'",
    },
    "healers": {
        "emblem": "✚",
        "envoy_names": ("Brother Kael", "Sister Mara", "Herbalist Olen"),
        "lore_id": "slate-healers-oath",
        "greeting_friendly": "Soft lantern smoke drifts beside cloaked medics as a calm wasteland hound sits peacefully at their heels. 'Rest, traveler — every wound deserves mercy.'",
        "greeting_cautious": "Wandering Healers raise open, bandaged palms. 'We carry no quarrel, only salves and clean water for those who walk in peace.'",
        "greeting_hostile": "Even wary, the Healers stand firm with calm dignity. 'We do not strike first, though we will not let the wounded be plundered.'",
    },
    "restorationists": {
        "emblem": "⚙",
        "envoy_names": ("Magister Solen", "Tech-Scout Daria", "Curator Pell"),
        "lore_id": "slate-tomb-security",
        "greeting_friendly": "Crisply outfitted scouts with polished Ancient sidearms check a brass slate. 'Competent field hands are rare — let us rebuild what was lost.'",
        "greeting_cautious": "Aloof Restorationist officers survey you behind tinted goggles. 'Do not meddle with intact Ancient hardware you cannot comprehend.'",
        "greeting_hostile": "Restorationist troopers form a crisp firing line. 'Unauthorized looters endanger priceless pre-Cataclysm archives. Stand back!'",
    },
    "the-followers-of-the-voice": {
        "emblem": "◈",
        "envoy_names": ("Cantor Nux", "Acolyte Bera", "Circuit-Deacon Tov"),
        "lore_id": "slate-followers-voice",
        "greeting_friendly": "Robed cultists swing copper censers and bow low in awe! 'Blessed be the Great Voice — you walk beside a sanctified Messenger of Logic!'",
        "greeting_cautious": "Machine-worshipping pilgrims chant softly around a blinking scrap beacon. 'Do you bring word from a living Shrine of Thought?'",
        "greeting_hostile": "Zealots raise shock-staves crackling with static! 'Heretic! You profane the sacred circuits of the Creators!'",
    },
    "the-ranks-of-the-fit": {
        "emblem": "♛",
        "envoy_names": ("Marshal Ursus", "Captain Reynard", "Brigadier Boar"),
        "lore_id": "slate-ranks-napoleon",
        "greeting_friendly": "Beneath a proud Tricolor gammadion banner, a towering uniformed mutant officer salutes crisply. 'Discipline! Merit! Code Napoleon shall civilize this wasteland!'",
        "greeting_cautious": "Crossbow ranks snap to attention behind an imposing mutant beast officer. 'State your allegiance — and declare any heavy Ancient ordnance!'",
        "greeting_hostile": "Drums thunder beneath the Tricolor banner! 'By decree of the Fit, surrender your Ancient arms for the glory of the Empire!'",
    },
    "the-archivists": {
        "emblem": "❖",
        "envoy_names": ("Archivist Pip", "Polisher Mib", "Temple-Keeper Zek"),
        "lore_id": "slate-archivists-temples",
        "greeting_friendly": "A bustling troop of sharp-eyed small humanoids clutches velvet polishing cloths! 'Oh! Shiny Ancient treasures! Will you trade for sacred artifacts?!'",
        "greeting_cautious": "Ten hooded Archivists peer from behind boulders, eyes glinting greedily at every metallic buckle on your belt.",
        "greeting_hostile": "The Archivists chatter furiously, raising weird mutated powers! 'If you will not sell the sacred relics to the Temple, we shall liberate them!'",
    },
    "the-radioactivists": {
        "emblem": "☢",
        "envoy_names": ("Cantor Radia", "Glowing-Brother Zeph", "Pilgrim Cinder"),
        "lore_id": "slate-radioactivists-glory",
        "greeting_friendly": "Ash-streaked pilgrims raise trembling hands in ecstasy! 'Behold one touched by the Radiant Divine Glory! Walk with us in the warm emerald light!'",
        "greeting_cautious": "Chanting Radioactivists circle a humming slag cairn, measuring your courage against the unseen glow.",
        "greeting_hostile": "Zealous fallout pilgrims hiss from the crater lip! 'The unblessed mock the Radiant Glory — flee our holy glass!'",
    },
    "the-created": {
        "emblem": "⬡",
        "envoy_names": ("'Merchant' Harlan", "'Clerk' Evelyn", "Unit-09 'Bram'"),
        "lore_id": "slate-created-infiltration",
        "greeting_friendly": "An uncannily poised traveler with unblinking eyes offers a precise nod. 'Efficiency favors mutual trade, biological associate.'",
        "greeting_cautious": "A soft-spoken traveler in spotless travel-wear studies your gear with disturbingly mechanical focus. They do not seem to sweat.",
        "greeting_hostile": "Synthetic skin splits along a jawline as cold optics flare! 'Biological interference detected. Requisitioning technological assets!'",
    },
}


def standing_label_for_score(score: int) -> str:
    """Return human-readable Cryptic Alliance standing label for a -100..+100 score."""
    val = int(score)
    if val <= -40:
        return "Hunted"
    if val <= -15:
        return "Hostile"
    if val < 0:
        return "Wary"
    if val < 15:
        return "Neutral"
    if val < 35:
        return "Respected"
    if val < 60:
        return "Trusted"
    return "Allied"


def _has_powered_tech(character: CharacterSheet) -> bool:
    if any(w.is_powered for w in character.equipped_weapons):
        return True
    if character.equipped_armor and character.equipped_armor.is_powered:
        return True
    return False


def _has_radiation_affinity(character: CharacterSheet) -> bool:
    for m in (*character.physical_mutations, *character.mental_mutations):
        n = m.name.lower()
        if any(tok in n for tok in ("radiation", "radiated", "energy", "absorption", "heat")):
            return True
    return any(
        isinstance(h, dict) and h.get("kind") == "pending_mutation"
        for h in character.active_hazards
    )


def evaluate_alliance_standing(
    alliance: dict[str, Any],
    character: CharacterSheet | None,
) -> dict[str, Any]:
    """Compute canonical 1978 faction reaction modifier, standing tier, and narrative reasons."""
    alliance_id = str(alliance.get("id") or "").strip().lower()
    profile = ALLIANCE_FLAVOR_PROFILES.get(alliance_id, {})
    in_campaign = has_active_campaign(character)
    rep = (
        int(get_campaign_faction_reputation(character).get(alliance_id, 0))
        if (character is not None and in_campaign)
        else 0
    )

    mod = 0
    reasons: list[str] = []

    if character is not None:
        ctype = character.character_type
        powered = _has_powered_tech(character)
        robot = get_active_companion_robot(character)
        rad_affinity = _has_radiation_affinity(character)

        if in_campaign:
            if rep >= 35:
                mod += 2
                reasons.append(f"Trusted standing ({rep:+d})")
            elif rep >= 15:
                mod += 1
                reasons.append(f"Respected standing ({rep:+d})")
            elif rep <= -35:
                mod -= 3
                reasons.append(f"Hunted enemy ({rep:+d})")
            elif rep <= -15:
                mod -= 2
                reasons.append(f"Hostile history ({rep:+d})")

        if alliance_id == "knights-of-genetic-purity":
            if ctype == CharacterType.PSH:
                mod += 3
                reasons.append("Pure Strain Human hailed as true-born kin (+3)")
            elif ctype == CharacterType.HUMANOID:
                mod -= 4
                reasons.append("Purists hunt mutated Humanoids (-4)")
            else:
                reasons.append("Purists hilariously fail to recognize Mutated Animals as non-pure (0)")
        elif alliance_id == "the-iron-society":
            if ctype == CharacterType.PSH:
                mod -= 4
                reasons.append("Iron Society despises Pure Strain Humans (-4)")
            else:
                mod += 2
                reasons.append("Mutant solidarity (+2)")
        elif alliance_id == "zoopremisists":
            if ctype == CharacterType.MUTATED_ANIMAL:
                mod += 3
                reasons.append("Mutated Animal hailed by the Zoopremisist cause (+3)")
            elif ctype == CharacterType.PSH:
                mod -= 3
                reasons.append("Pure Strain Humans distrusted as old oppressors (-3)")
        elif alliance_id == "brotherhood-of-thought":
            mod += 2
            reasons.append("Brotherhood welcomes all intelligent beings (+2)")
        elif alliance_id == "healers":
            mod += 3
            reasons.append("Healers aid every wounded traveler without prejudice (+3)")
        elif alliance_id == "seekers":
            if powered:
                mod -= 3
                reasons.append("Visible powered Ancient tech enrages the Seekers (-3)")
            if robot is not None:
                mod -= 2
                reasons.append("Companion robot draws fierce Seeker suspicion (-2)")
            if not powered and robot is None and ctype != CharacterType.MUTATED_ANIMAL:
                mod += 1
                reasons.append("Low-tech traveler meets Seeker approval (+1)")
        elif alliance_id == "friends-of-entropy":
            mod -= 3
            reasons.append("Red Death cultists despise all living things (-3)")
            if robot is not None:
                mod -= 2
                reasons.append("Companion robot inflames their hatred of machines (-2)")
        elif alliance_id == "the-followers-of-the-voice":
            if robot is not None:
                mod += 3
                reasons.append(f"Companion robot {robot.get('name', 'unit')} revered as a Voice Messenger (+3)")
            elif powered:
                mod += 1
                reasons.append("Ancient tech revered as sacred hardware (+1)")
        elif alliance_id == "the-archivists":
            if powered or robot is not None:
                mod += 1
                reasons.append("Archivists eagerly covet your Ancient hardware (+1)")
        elif alliance_id == "the-radioactivists":
            if rad_affinity:
                mod += 3
                reasons.append("Touched by radiation — hailed as blessed by the Radiant Glory (+3)")
        elif alliance_id == "the-ranks-of-the-fit":
            if ctype == CharacterType.MUTATED_ANIMAL:
                mod += 2
                reasons.append("Intelligent Mutated Animal respected as officer material (+2)")
            if powered:
                mod -= 1
                reasons.append("Imperial scouts covet heavy Ancient weaponry (-1)")
        elif alliance_id == "restorationists":
            if ctype == CharacterType.PSH or character.attributes.intelligence >= 14:
                mod += 1
                reasons.append("Sharp intellect / Pure Strain heritage valued by Restorationists (+1)")
        elif alliance_id == "the-created":
            if robot is not None:
                mod += 1
                reasons.append("Machine escort intrigues covert Created agents (+1)")
            else:
                mod -= 1
                reasons.append("Covertly cool toward biological outsiders (-1)")

    return {
        "alliance_id": alliance_id,
        "emblem": profile.get("emblem", "⚑"),
        "emblem_url": resolve_alliance_emblem_url(alliance_id),
        "in_campaign": in_campaign,
        "reputation": rep if in_campaign else None,
        "standing": standing_label_for_score(rep) if in_campaign else "No Campaign",
        "reaction_mod": mod,
        "reasons": reasons or ["No strong faction bias yet."],
        "lore_id": profile.get("lore_id"),
    }


def adjust_faction_reputation(
    character: CharacterSheet,
    alliance_id: str,
    delta: int,
) -> tuple[int, str, CharacterSheet]:
    """Adjust campaign-scoped Cryptic Alliance standing clamped to [-100, +100]."""
    if not has_active_campaign(character):
        raise CampaignConflictError(
            "Faction standing is only tracked inside an active solo campaign."
        )
    key = str(alliance_id or "").strip().lower()
    if not key:
        return 0, "Neutral", character.model_copy(deep=True)
    campaign = get_active_campaign(character)
    assert campaign is not None
    rep_map = dict(campaign["factions"]["reputation"])
    new_score = max(-100, min(100, int(rep_map.get(key, 0)) + int(delta)))
    rep_map[key] = new_score
    campaign["factions"]["reputation"] = rep_map
    campaign["campaign_revision"] = max(1, int(campaign.get("campaign_revision") or 1)) + 1
    updated = character.model_copy(
        deep=True,
        update={
            "solo_campaign": campaign,
            "faction_reputation": dict(rep_map),
        },
    )
    updated = refresh_explorer_titles(updated)
    return new_score, standing_label_for_score(new_score), updated


def pick_alliance_envoy_dialogue(
    alliance: dict[str, Any],
    attitude_band: str,
    rng: random.Random | None = None,
) -> tuple[str, str, str]:
    """Return ``(envoy_name, emblem, dialogue_quote)`` for a Cryptic Alliance encounter."""
    gen = rng if rng is not None else random.Random()
    aid = str(alliance.get("id") or "").strip().lower()
    profile = ALLIANCE_FLAVOR_PROFILES.get(aid, {})
    envoys = profile.get("envoy_names") or ("Faction Envoy", "Outpost Speaker")
    envoy = str(gen.choice(envoys))
    emblem = str(profile.get("emblem") or "⚑")
    quote_key = f"greeting_{attitude_band}"
    quote = str(
        profile.get(quote_key)
        or profile.get("greeting_cautious")
        or "Armed figures watch your approach from beneath faded wasteland banners."
    )
    return envoy, emblem, quote


# ---------------------------------------------------------------------------
# 6. Signature Mutation, Character Type, & Attribute Field Choices
# ---------------------------------------------------------------------------

_SIGNATURE_ARCHETYPES: tuple[dict[str, Any], ...] = (
    {
        "key": "sig_force_barrier",
        "tag": "MUTATION",
        "contexts": ("radiation", "vault_objective", "vignette", "encounter", "ambush", "robot"),
        "mutations": (
            "force field generation",
            "repulsion field",
            "molecular disruption",
            "absorption",
        ),
        "label_by_context": {
            "radiation": "Project {source} Barrier (Deflect Fallout & Grab Loot)",
            "vault_objective": "Force-Seal Breach with {source} (+Bonus Vault Salvage)",
            "encounter": "Project {source} Wall to Hold Foe Back (Safe Escape + XP)",
            "ambush": "Snap {source} Dome Around Camp (Break Ambush + XP)",
            "robot": "Block Optical Array with {source} (Clean Bypass + XP)",
            "vignette": "Use {source} to Master the Anomaly",
        },
        "attr": "mental_strength",
        "threshold": 11,
    },
    {
        "key": "sig_psychic_link",
        "tag": "PSIONIC",
        "contexts": ("alliance", "encounter", "vignette"),
        "mutations": (
            "telepathy",
            "empathy",
            "mental blast",
            "illusion generation",
            "will force",
            "life leech",
            "intuition",
            "precognition",
            "telekinesis",
            "plant control",
        ),
        "label_by_context": {
            "alliance": "Use {source} to Read Envoy Intent (+Guaranteed Insight & Standing)",
            "encounter": "Project {source} Calm Across the Wild Mind (Peaceful Resolve + XP)",
            "vignette": "Probe with {source} (Psychic Solution)",
        },
        "attr": "mental_strength",
        "threshold": 11,
    },
    {
        "key": "sig_stealth_mobility",
        "tag": "MUTATION",
        "contexts": ("encounter", "ambush", "robot", "vignette"),
        "mutations": (
            "chameleon powers",
            "wings",
            "teleportation",
            "density control",
            "increased speed",
            "heightened agility",
            "heightened dexterity",
        ),
        "label_by_context": {
            "encounter": "Vanish via {source} (Superior Evasion + XP)",
            "ambush": "Vault Clear Using {source} (Clean Escape + XP)",
            "robot": "Outmaneuver Sensors via {source} (Clean Bypass + XP)",
            "vignette": "Slip Inside Using {source}",
        },
        "attr": "dexterity",
        "threshold": 10,
    },
    {
        "key": "sig_energy_tech",
        "tag": "MUTATION",
        "contexts": ("vault_objective", "robot", "vignette", "medical_bunker"),
        "mutations": (
            "electrical generation",
            "heat generation",
            "light generation",
            "light wave manipulation",
            "sonic attack ability",
            "radiated eyes",
            "scientific genius capability",
            "genius capability",
            "heightened intelligence",
        ),
        "label_by_context": {
            "vault_objective": "Overload Vault Conduit via {source} (+Extra Relics & Lore)",
            "robot": "Disrupt Relay Frequency with {source} (Stand Down + XP)",
            "medical_bunker": "Jumpstart Hidden Clinic Vault with {source}",
            "vignette": "Channel {source} into the Ancient Mechanism",
        },
        "attr": "intelligence",
        "threshold": 10,
    },
    {
        "key": "sig_mutant_might",
        "tag": "MUTATION",
        "contexts": ("encounter", "vault_objective", "vignette"),
        "mutations": (
            "taller",
            "heightened strength",
            "total carapace",
            "partial carapace",
            "quills/spines",
            "quills",
            "spines",
            "multiple body parts",
            "oversized body parts",
        ),
        "label_by_context": {
            "encounter": "Intimidate with {source} (Show of Wasteland Might)",
            "vault_objective": "Heave Jammed Bulkhead with {source} (+Bonus Vault Haul)",
            "vignette": "Use {source} to Force the Heavy Mechanism",
        },
        "attr": "physical_strength",
        "threshold": 11,
    },
    {
        "key": "sig_wild_senses",
        "tag": "INSTINCT",
        "contexts": ("encounter", "vignette", "ruin_cache"),
        "mutations": (
            "radar",
            "sonar",
            "heightened senses",
            "infra-red vision",
            "infrared vision",
            "ultra-violet vision",
            "ultraviolet vision",
            "directional sense",
        ),
        "label_by_context": {
            "encounter": "Track Blind Spot via {source} (Tactical Bypass + XP)",
            "vignette": "Scan Hidden Compartment via {source}",
            "ruin_cache": "Sweep Sealed Sub-Vault with {source}",
        },
        "attr": "intelligence",
        "threshold": 10,
    },
)


def get_signature_field_choices(
    character: CharacterSheet,
    context: str,
    *,
    max_choices: int = 1,
) -> list[dict[str, Any]]:
    """Return bespoke gold-trimmed exploration choices unlocked by the explorer's real build."""
    ctx_key = str(context or "").strip().lower()
    active_muts = [
        m for m in (*character.physical_mutations, *character.mental_mutations) if not m.is_defect
    ]
    mut_names_lower = [(m.name, m.name.strip().lower()) for m in active_muts]

    choices: list[dict[str, Any]] = []
    for arch in _SIGNATURE_ARCHETYPES:
        if ctx_key not in arch["contexts"]:
            continue
        matched_name: str | None = None
        for orig_name, low_name in mut_names_lower:
            if any(tok in low_name for tok in arch["mutations"]):
                matched_name = orig_name
                break
        if matched_name:
            tmpl = arch["label_by_context"].get(ctx_key) or "Invoke {source}"
            choices.append(
                {
                    "id": arch["key"],
                    "label": tmpl.format(source=matched_name),
                    "style": "signature",
                    "signature_tag": arch["tag"],
                    "signature_source": matched_name,
                    "attr": arch["attr"],
                }
            )
            if len(choices) >= max_choices:
                return choices

    # Character-type & high-attribute signature fallbacks so PSH and Mutated Animals ALWAYS shine!
    if len(choices) < max_choices and character.character_type == CharacterType.PSH:
        if ctx_key in ("vault_objective", "medical_bunker", "vignette"):
            choices.append(
                {
                    "id": "sig_psh_biometrics",
                    "label": "Invoke Pure Strain Human Biometrics (Legacy Ancient Access)",
                    "style": "signature",
                    "signature_tag": "PURE STRAIN",
                    "signature_source": "Pure Strain Human Heritage",
                    "attr": "intelligence",
                }
            )
    if len(choices) < max_choices and character.character_type == CharacterType.MUTATED_ANIMAL:
        species = character.base_animal_species or "Mutant Beast"
        if ctx_key in ("encounter", "ambush", "vignette"):
            choices.append(
                {
                    "id": "sig_beast_instinct",
                    "label": f"Trust {species} Wasteland Instincts (Keen Scent & Reflex)",
                    "style": "signature",
                    "signature_tag": "BEAST KIN",
                    "signature_source": f"{species} Instincts",
                    "attr": "dexterity",
                }
            )
    if len(choices) < max_choices and character.attributes.physical_strength >= 16:
        if ctx_key in ("vault_objective", "vignette", "encounter"):
            choices.append(
                {
                    "id": "sig_mutant_might",
                    "label": f"Mighty Feats of Strength (PS {character.attributes.physical_strength})",
                    "style": "signature",
                    "signature_tag": "PS MIGHT",
                    "signature_source": f"Physical Strength {character.attributes.physical_strength}",
                    "attr": "physical_strength",
                }
            )
    return choices[:max_choices]


def defect_flavor_echo(character: CharacterSheet, rng: random.Random | None = None) -> str | None:
    """Return an evocative roleplay sentence acknowledging a character's defect when dramatic."""
    defects = [m for m in (*character.physical_mutations, *character.mental_mutations) if m.is_defect]
    if not defects:
        return None
    gen = rng if rng is not None else random.Random()
    picked = gen.choice(defects)
    name = picked.name
    explorer = character.name or "Explorer"
    low = name.lower()
    if "pain" in low:
        return (
            f"Every jagged scrape burns twice as fiercely under {explorer}'s {name}, "
            "yet iron nerve keeps them moving forward."
        )
    if "vision" in low:
        return f"Squinting past the blur of {name}, {explorer} relies on sharp instincts to read the horizon."
    if "phobia" in low or "fear" in low or "hostility" in low:
        return f"Despite the prickly pull of {name}, {explorer} steadies breathing and holds the line."
    return f"Living with {name} is never easy in 2471, yet {explorer} turns hard survival into grit."


# ---------------------------------------------------------------------------
# 7. Weird Gamma World Interactive Wasteland Vignettes
# ---------------------------------------------------------------------------

WASTELAND_VIGNETTES: tuple[dict[str, Any], ...] = (
    {
        "id": "mech_land_farm",
        "title": "Automated Mech-Land Farm #19",
        "terrains": ("clear", "forest", "water_areas"),
        "scene_image": "/assets/images/scenes/poi-mech-land.webp",
        "speaker": "Agri-Drone Harvester-07",
        "speaker_role": "Pre-Cataclysm Mech-Land Caretaker",
        "dialogue": (
            "ATTENTION ORGANIC UNIT. CROPS REACHED OPTIMAL LUMINESCENCE 148 YEARS AGO. "
            "PRESENT STAGE I.D. FOR CANNED RATION DISPENSATION OR STEP CLEAR OF THE DURALLOY FENCE."
        ),
        "prose": (
            "Behind a humming duralloy fence, dome-headed chrome harvesters gently prune rows of glowing "
            "golden corn beneath a cracked geodesic silo dome. Crates of sealed Ancient food cans sit stacked "
            "just inside the loading gate."
        ),
        "success_prose": (
            "Green status lamps blink down the Mech-Land chute! {explorer} outsmarts Harvester-07's century-old "
            "crop ledger and hauls away sealed Golden Age provisions while chrome mowers chime politely."
        ),
        "twist_prose": (
            "An overzealous irrigation nozzle blasts {explorer} with scalding fertilizer steam as Harvester-07 "
            "squawks an agricultural citation — stinging bruises, yet a priceless data-card pops out of the chute!"
        ),
        "lore_id": "slate-mech-land-directive",
        "choices": [
            {"id": "vig_primary", "label": "Reprogram Dispenser Terminal (IN Check · Rations & Lore)", "style": "primary"},
            {"id": "vig_secondary", "label": "Slip Under Perimeter Fence (DX Check · Grab Crate)", "style": "secondary"},
            {"id": "vig_safe", "label": "Wave Peacefully & Take Surplus Field Beans (+Heal & XP)", "style": "secondary"},
        ],
        "primary_attr": "intelligence",
        "primary_reward": "supplies_and_lore",
        "secondary_attr": "dexterity",
        "secondary_reward": "domars_and_supplies",
        "safe_reward": "heal_and_xp",
    },
    {
        "id": "think_tank_kiosk",
        "title": "The Chattering Civic Think-Tank Kiosk",
        "terrains": ("ruins", "clear", "mountains"),
        "scene_image": "/assets/images/scenes/sector-7-shattered-spire.webp",
        "speaker": "MUNICIPAL-AI 'CIVIC-7'",
        "speaker_role": "Cracked 2321 Transit Terminal",
        "dialogue": (
            "WELCOME CITIZEN! YOUR AIR-CUSHION VEHICLE REGISTRATION EXPIRED IN APRIL 2322. "
            "SOLVE ONE CIVIC VERIFICATION QUERY TO WAIVE PENALTY AND ACCESS SECTOR ARCHIVES!"
        ),
        "prose": (
            "Half-buried in ivy-draped marble, an amber CRT kiosk flickers to life as you pass, spitting "
            "sparks and cheerful pre-Cataclysm chimes. Its vault-drawer still hums with sealed maintenance tokens."
        ),
        "success_prose": (
            "CIVIC-7 plays a jaunty pre-Collapse chime as its amber screen unlocks! {explorer} downloads "
            "crisp sector bearings and empties the municipal token drawer before the CRT flickers quiet."
        ),
        "twist_prose": (
            "CIVIC-7 shrieks 'UNPAID PARKING ARREARS!' and discharges an electrostatic warning jolt across "
            "{explorer}'s knuckles before spitting out a scorched archival printout anyway."
        ),
        "lore_id": "slate-stage-id-protocol",
        "choices": [
            {"id": "vig_primary", "label": "Outwit the Civic AI Quiz (IN Check · Reveal Map POI & Lore)", "style": "primary"},
            {"id": "vig_secondary", "label": "Bluff as Municipal Inspector (CH Check · Collect Petty Cash Domars)", "style": "secondary"},
            {"id": "vig_safe", "label": "Copy Flickering Data-Log Quietly (+Lore & XP)", "style": "secondary"},
        ],
        "primary_attr": "intelligence",
        "primary_reward": "reveal_and_lore",
        "secondary_attr": "charisma",
        "secondary_reward": "domars_high",
        "safe_reward": "lore_and_xp",
    },
    {
        "id": "duralloy_convoy",
        "title": "Frozen Duralloy Highway Convoy",
        "terrains": ("clear", "desert", "ruins"),
        "scene_image": "/assets/images/scenes/sector-rustbelt-deadlands.webp",
        "speaker": "Convoy Beacon #44",
        "speaker_role": "Looping Shadow Years Distress Tape",
        "dialogue": (
            "THIS IS FREIGHT LEADER DELTA-9... CAPITAL SKY JUST TURNED WHITE... SEALING CARGO PODS... "
            "IF ANYONE HEARS THIS AFTER THE FIRES, THE MEDICINE IS IN POD THREE..."
        ),
        "prose": (
            "Three streamlined air-cushion haulers rest tilted along a sheared duralloy overpass, their alloy "
            "hulls untouched by rust even after a century and a half. One armored pod latch still blinks amber."
        ),
        "success_prose": (
            "Pneumatic seals sigh open for the first time since April 2322! {explorer} pulls preserved freight "
            "cleanly from Pod Three while the old Shadow Years distress loop finally clicks silent."
        ),
        "twist_prose": (
            "A spring-loaded cargo lock snaps violently back across {explorer}'s forearm as pressurized dust "
            "erupts from the hauler, leaving a smarting bruise and a charred transit log."
        ),
        "lore_id": "slate-duralloy-charter",
        "choices": [
            {"id": "vig_primary", "label": "Crack Pod Three Seal (IN/DX Check · Relic or Meds + Lore)", "style": "primary"},
            {"id": "vig_secondary", "label": "Pry Open Fuel Lockers (PS Check · Domars & Supplies)", "style": "secondary"},
            {"id": "vig_safe", "label": "Salvage Loose Trim & Record Beacon (+Domars & Lore)", "style": "secondary"},
        ],
        "primary_attr": "intelligence",
        "primary_reward": "relic_and_lore",
        "secondary_attr": "physical_strength",
        "secondary_reward": "domars_and_supplies",
        "safe_reward": "domars_and_lore",
    },
    {
        "id": "shuttle_wreck",
        "title": "Downed Ancient Orbital Shuttle Pod",
        "terrains": ("desert", "mountains", "radioactive_zones"),
        "scene_image": "/assets/images/scenes/sector-starport-omega.webp",
        "speaker": "Flight Recorder",
        "speaker_role": "Cracked Titanium Cockpit",
        "dialogue": (
            "WARNING: AUXILIARY FUSION CELL AT 4% INTEGRITY. STARPORT OMEGA TELEMETRY CORRUPTED. "
            "EMERGENCY SURVIVAL LOCKER READY FOR CREW RETRIEVAL."
        ),
        "prose": (
            "A scorched white-and-gold orbital escape pod lies wedged deep in vitrified rock. Pale heat "
            "shimmers from the rear thruster ring, but the intact cockpit locker glints with genuine Ancient gear."
        ),
        "success_prose": (
            "Braving the warm titanium deck, {explorer} unlatches the astronaut crew bay and pulls genuine "
            "pre-Cataclysm starport hardware out of the cracked escape pod!"
        ),
        "twist_prose": (
            "Superheated coolant hisses from a fractured thruster valve, scorching {explorer}'s glove as they "
            "dive clear with the pod's black-box flight log clutched tight."
        ),
        "lore_id": "slate-spaceport-bay-9",
        "choices": [
            {"id": "vig_primary", "label": "Brave the Hot Hull for Crew Locker (CN Check · Guaranteed Relic!)", "style": "primary"},
            {"id": "vig_secondary", "label": "Download Flight Recorder Safely (IN Check · Reveal Vault Bearing & Lore)", "style": "secondary"},
            {"id": "vig_safe", "label": "Strip Cool Outer Alloy Panels (+Domars & XP)", "style": "secondary"},
        ],
        "primary_attr": "constitution",
        "primary_reward": "relic_and_lore",
        "secondary_attr": "intelligence",
        "secondary_reward": "reveal_and_lore",
        "safe_reward": "domars_and_xp",
    },
    {
        "id": "wandering_caravan",
        "title": "Tinker's Mutant Caravan",
        "terrains": ("clear", "desert", "water_areas", "forest"),
        "scene_image": "/assets/images/scenes/poi-settlement.webp",
        "speaker": "Caravan Master Bramble",
        "speaker_role": "Two-Headed Mutant Peddler",
        "dialogue": (
            "Easy, friend! Both of my heads agree you look like someone who knows the difference between "
            "an exploding metal egg and a harmless toaster! Care to swap trail news or grab fresh field salves?"
        ),
        "prose": (
            "Six shaggy mutant pack-beasts jingle with hanging lanterns, copper kettles, and salvaged alloy "
            "plates. The cheerful caravan crew waves you over beside their steaming tea samovar."
        ),
        "success_prose": (
            "Both of Bramble's heads burst into laughter over spiced reed tea! {explorer} wins the caravan's "
            "trust, walking off with fresh frontier intel, sharp barter coin, and full canteens."
        ),
        "twist_prose": (
            "A spooked six-legged pack-beast kicks a kettle rack onto {explorer}'s shin mid-haggle — Bramble "
            "apologizes profusely in stereo and presses trail notes into your palm."
        ),
        "lore_id": "slate-curiosity-value",
        "choices": [
            {"id": "vig_primary", "label": "Swap Maps & Trail Stories (CH Check · Reveal Hidden Hex & Domars)", "style": "primary"},
            {"id": "vig_secondary", "label": "Trade Spare Scrap for Field Antidote & Rations", "style": "secondary"},
            {"id": "vig_safe", "label": "Share Hot Tea by the Wagons (+Heal & XP)", "style": "secondary"},
        ],
        "primary_attr": "charisma",
        "primary_reward": "reveal_and_domars",
        "secondary_attr": "charisma",
        "secondary_reward": "supplies_guaranteed",
        "safe_reward": "heal_and_xp",
    },
    {
        "id": "singing_crystals",
        "title": "The Singing Crystal Gorge",
        "terrains": ("mountains", "radioactive_zones", "desert"),
        "scene_image": "/assets/images/scenes/sector-glass-crater-basin.webp",
        "speaker": "Resonant Harmonic Echo",
        "speaker_role": "Psychic Mineral Formation",
        "dialogue": (
            "A soft silver chord vibrates inside your skull — half lullaby, half pre-Cataclysm radio broadcast "
            "caught inside vitrified quartz since the fires of 2322."
        ),
        "prose": (
            "Translucent emerald-gold crystal spires ring a narrow canyon, humming in uncanny harmony whenever "
            "the wasteland breeze brushes their faceted edges."
        ),
        "success_prose": (
            "The crystalline chorus snaps into razor focus inside {explorer}'s mind, revealing a crystal-clear "
            "echo of the final Shadow Years broadcasts and glittering shards worth heavy domars!"
        ),
        "twist_prose": (
            "A sudden high-pitched dissonance shatters a nearby quartz needle, nicking {explorer}'s cheek "
            "while leaving a haunting fragment of 2322 memory ringing in their temples."
        ),
        "lore_id": "slate-apocalypse-rumor",
        "choices": [
            {"id": "vig_primary", "label": "Attune Mind to the Harmonic Echo (MS Check · +90 XP & Lore)", "style": "primary"},
            {"id": "vig_secondary", "label": "Chip Off Resonance Shards (DX Check · High Domars)", "style": "secondary"},
            {"id": "vig_safe", "label": "Listen Briefly & Mark the Ridge (+XP)", "style": "secondary"},
        ],
        "primary_attr": "mental_strength",
        "primary_reward": "xp_and_lore",
        "secondary_attr": "dexterity",
        "secondary_reward": "domars_high",
        "safe_reward": "lore_and_xp",
    },
    {
        "id": "trapped_mutant_beast",
        "title": "Snared Wasteland Hound-Kit",
        "terrains": ("forest", "water_areas", "clear"),
        "scene_image": "/assets/images/scenes/terrain-forest.webp",
        "speaker": "Wounded Mutant Beast",
        "speaker_role": "Silver-Furred Wasteland Tracker",
        "dialogue": (
            "Amber eyes blink nervously through rusted wire loops; the small three-tailed creature whimpers "
            "softly and nudges a gleaming brass cylinder half-buried beside its paw."
        ),
        "prose": (
            "A rusted poacher's snare pins a clever-eyed mutant hound beneath a fallen highway sign. "
            "No raiders appear nearby, though its frantic whining might draw predators."
        ),
        "success_prose": (
            "Freed from the rusted wire, the three-tailed hound-kit licks {explorer}'s gauntlet gratefully, "
            "digs up a hidden poacher's coin tube, and bounds happily into the brambles."
        ),
        "twist_prose": (
            "Panicking for a split second before the snare pops free, the hound-kit nips {explorer}'s wrist "
            "and sprints away — leaving behind a small scout badge scratched in the roots."
        ),
        "lore_id": "slate-healers-oath",
        "choices": [
            {"id": "vig_primary", "label": "Calm & Free the Snared Beast (CH Check · Hidden Cache & +75 XP)", "style": "primary"},
            {"id": "vig_secondary", "label": "Cut Wire Fast with Brute Force (PS Check · Quick Rescue & XP)", "style": "secondary"},
            {"id": "vig_safe", "label": "Leave Trail Rations Nearby & Move On (+XP)", "style": "secondary"},
        ],
        "primary_attr": "charisma",
        "primary_reward": "domars_and_xp",
        "secondary_attr": "physical_strength",
        "secondary_reward": "domars_and_xp",
        "safe_reward": "xp_only",
    },
    {
        "id": "android_impostor",
        "title": "The Unblinking Pilgrim at the Crossroads",
        "terrains": ("clear", "ruins", "water_areas"),
        "scene_image": "/assets/images/scenes/terrain-water_areas.webp",
        "speaker": "'Brother' Corin",
        "speaker_role": "Suspiciously Spotless Traveler",
        "dialogue": (
            "Greetings, fellow organic citizen! Tell me: have you located any intact nuclear batteries or "
            "functional Ancient Vault coordinates in this sector? Asking purely for human village welfare."
        ),
        "prose": (
            "Standing calmly beside a mossy bridge piling in impossibly clean boots, the traveler smiles with "
            "mathematical symmetry. Not a single mosquito lands on their skin — a classic sign of The Created."
        ),
        "success_prose": (
            "'Brother' Corin's left eyelid clicks half a beat late as {explorer} calls the bluff! Rather than "
            "risk exposure, the synthetic agent surrenders genuine sector coordinates and vanishes down the reeds."
        ),
        "twist_prose": (
            "Corin flashes a blinding wrist-strobe that leaves {explorer} blinking bruised spots in the gravel, "
            "though a dropped Created cipher-tag remains gleaming at the crossroads."
        ),
        "lore_id": "slate-created-infiltration",
        "choices": [
            {"id": "vig_primary", "label": "Unmask Their Synthetic Tells (IN/MS Check · Leverage Sector Map Intel!)", "style": "primary"},
            {"id": "vig_secondary", "label": "Play Along & Swap Fake Coordinates (CH Check · Pocket Domars)", "style": "secondary"},
            {"id": "vig_safe", "label": "Nod Politely & Keep Walking (+Lore & XP)", "style": "secondary"},
        ],
        "primary_attr": "intelligence",
        "primary_reward": "reveal_and_lore",
        "secondary_attr": "charisma",
        "secondary_reward": "domars_high",
        "safe_reward": "lore_and_xp",
    },
    {
        "id": "ancient_arcade",
        "title": "The Preserved Pre-Collapse Relic Kiosk",
        "terrains": ("ruins", "forest", "desert"),
        "scene_image": "/assets/images/scenes/sector-7-shattered-spire.webp",
        "speaker": "Faded Hologram Greeter",
        "speaker_role": "2319 Department Pavilion",
        "dialogue": (
            "HURRY! SPRING CLEARANCE ON MICROWAVE OVENS, BRASS HORNS, AND PERSONAL ENERGY CELLS! "
            "EVERY ITEM GUARANTEED FOR THE NEXT TEN YEARS!"
        ),
        "prose": (
            "Behind a cracked display window miraculously spared from rain, bizarre domestic wonders of the "
            "Ancients gleam on dusty chrome shelves — treasures to village shamans and Archivists alike."
        ),
        "success_prose": (
            "Stepping smoothly around the blinking hologram projector, {explorer} clears the back security "
            "cage and packs pristine Ancient wares that will turn heads back at Haven Outpost!"
        ),
        "twist_prose": (
            "A rusted rolling shutter drops half a meter onto {explorer}'s shoulder as the display alarm "
            "honks weakly — a scraped collarbone, yet the kiosk catalog survives intact."
        ),
        "lore_id": "slate-curiosity-value",
        "choices": [
            {"id": "vig_primary", "label": "Check Back Security Office (IN Check · True Ancient Relic Chance!)", "style": "primary"},
            {"id": "vig_secondary", "label": "Fill Pack with High-Value Curiosities (+Domars & Curiosity)", "style": "secondary"},
            {"id": "vig_safe", "label": "Study the Hologram Broadcast (+Lore & XP)", "style": "secondary"},
        ],
        "primary_attr": "intelligence",
        "primary_reward": "relic_and_lore",
        "secondary_attr": "dexterity",
        "secondary_reward": "domars_and_curiosity",
        "safe_reward": "lore_and_xp",
    },
    {
        "id": "spore_shrine",
        "title": "The Bioluminescent Mushroom Shrine",
        "terrains": ("forest", "water_areas"),
        "scene_image": "/assets/images/scenes/sector-bramble-verge.webp",
        "speaker": "Spore-Keeper Mallow",
        "speaker_role": "Plant-Touched Hermit",
        "dialogue": (
            "Breathe slow, traveler. The roots remember where the metal doors sleep beneath the hills. "
            "Share a tale of the outer waste and taste cool spring water."
        ),
        "prose": (
            "Lantern-sized glowing toadstools ring a crystal spring bubbling up through a cracked ceramic pipe. "
            "A serene moss-cloaked hermit tends dried herbs beside woven wind-chimes."
        ),
        "success_prose": (
            "Cool mineral water and glowing root-tea knit {explorer}'s fatigue away while Mallow traces "
            "secret subterranean bearings across the wet flagstones."
        ),
        "twist_prose": (
            "A startled puffball bursts in golden coughing spores across {explorer}'s face — eyes watering "
            "and lungs burning briefly before Mallow hands over a dried lore parchment."
        ),
        "lore_id": "slate-mutation-awakening",
        "choices": [
            {"id": "vig_primary", "label": "Share Wasteland Tales & Meditate (MS/CH Check · Heal & Reveal Hex)", "style": "primary"},
            {"id": "vig_secondary", "label": "Gather Herbal Antidote Salves (+Field Antidote & Heal)", "style": "secondary"},
            {"id": "vig_safe", "label": "Drink Cool Spring Water (+Heal & XP)", "style": "secondary"},
        ],
        "primary_attr": "charisma",
        "primary_reward": "heal_and_reveal",
        "secondary_attr": "intelligence",
        "secondary_reward": "supplies_guaranteed",
        "safe_reward": "heal_and_xp",
    },
    {
        "id": "submerged_subway_car",
        "title": "The Drowned Air-Train Car",
        "terrains": ("water_areas", "ruins"),
        "scene_image": "/assets/images/scenes/sector-old-metro-floodplain.webp",
        "speaker": "Conductor Loop #12",
        "speaker_role": "Half-Sunken Mag-Rail Commuter Car",
        "dialogue": (
            "NEXT STOP: CENTRAL EXCHANGE PLAZA... PLEASE MIND THE FLOODED PLATFORM AND RETAIN YOUR "
            "COMMUTER PASS FOR STAGE II INSPECTION..."
        ),
        "prose": (
            "Half-submerged in emerald marsh water, a sleek pre-Collapse transit car tilts against broken "
            "concrete piers. Dry luggage racks above the waterline still hold sealed aluminum valises."
        ),
        "success_prose": (
            "Balancing nimbly across corroded handrails above the dark water, {explorer} pries open the "
            "conductor's dry lockbox and recovers genuine pre-Cataclysm salvage!"
        ),
        "twist_prose": (
            "A slick floorplate tips {explorer} knee-deep into rusted rebar and brackish sludge — scraped "
            "shins, yet a waterproof transit map floats straight into hand."
        ),
        "lore_id": "slate-shadow-years-dispatch",
        "choices": [
            {"id": "vig_primary", "label": "Climb to Conductor's Lockbox (DX Check · Guaranteed Relic Chance!)", "style": "primary"},
            {"id": "vig_secondary", "label": "Fish Out Commuter Valises (PS Check · Domars & Curiosity)", "style": "secondary"},
            {"id": "vig_safe", "label": "Read Preserved Subway Route Map (+Lore & XP)", "style": "secondary"},
        ],
        "primary_attr": "dexterity",
        "primary_reward": "relic_and_lore",
        "secondary_attr": "physical_strength",
        "secondary_reward": "domars_and_curiosity",
        "safe_reward": "lore_and_xp",
    },
    {
        "id": "radioactivist_procession",
        "title": "Pilgrims of the Radiant Cairn",
        "terrains": ("radioactive_zones", "desert"),
        "scene_image": "/assets/images/scenes/sector-glass-crater-basin.webp",
        "speaker": "Cantor Radia",
        "speaker_role": "Ash-Robed Fallout Pilgrim",
        "dialogue": (
            "Praise the warm emerald light, traveler! Leave an offering upon our glass cairn and receive "
            "the blessed coordinates of an untouched Tomb of the Ancients!"
        ),
        "prose": (
            "Seven chanting pilgrims wrapped in lead-threaded cloaks ring a pyramid of fused green trinitite "
            "glass. Sealed pre-Collapse supply tins sit neatly beside their smoking censers."
        ),
        "success_prose": (
            "Impressed by {explorer}'s steady nerve beside the glowing glass, Cantor Radia blesses their "
            "pack with trail intel and a gleaming pouch of frontier domars."
        ),
        "twist_prose": (
            "A hot shard of trinitite blisters {explorer}'s palm through thin leather as the pilgrims gasp "
            "and hurry onward, dropping a folded fallout chant-sheet in the ash."
        ),
        "lore_id": "slate-radioactivists-glory",
        "choices": [
            {"id": "vig_primary", "label": "Speak Reverently of the Radiant Glory (CH Check · Reveal POI & Lore)", "style": "primary"},
            {"id": "vig_secondary", "label": "Endure the Warm Glass Circle (CN Check · High Domars & Lore)", "style": "secondary"},
            {"id": "vig_safe", "label": "Bow Respectfully from Upwind (+Lore & XP)", "style": "secondary"},
        ],
        "primary_attr": "charisma",
        "primary_reward": "reveal_and_lore",
        "secondary_attr": "constitution",
        "secondary_reward": "domars_high",
        "safe_reward": "lore_and_xp",
    },
    {
        "id": "rogue_household_servo",
        "title": "The Polite Household Servo",
        "terrains": ("ruins", "clear"),
        "scene_image": "/assets/images/scenes/poi-mech-land.webp",
        "speaker": "Unit 'JEEVES-4'",
        "speaker_role": "Dust-Covered Household Robotoid",
        "dialogue": (
            "Good afternoon, guest! The suburban dining terrace appears mildly cratered today. Shall I "
            "fetch first-aid bandages or polish your curious primitive footwear?"
        ),
        "prose": (
            "A dented pastel-blue household servo sweeps imaginary dust off a collapsed bungalow patio with "
            "a bent chrome broom, its belly compartment rattling with intact domestic curiosities."
        ),
        "success_prose": (
            "Delighted to serve a polite guest after 149 lonely years, JEEVES-4 pops open its polished "
            "pantry hatch and presents {explorer} with fresh medical salves and gleaming pre-Collapse trinkets!"
        ),
        "twist_prose": (
            "JEEVES-4's malfunctioning vacuum hose latches fiercely onto {explorer}'s sleeve before shorting "
            "out in a puff of sparks — bruised elbow, plus an intact domestic service manual."
        ),
        "lore_id": "slate-golden-age",
        "choices": [
            {"id": "vig_primary", "label": "Issue Proper Household Guest Code (IN Check · Supplies & Curiosity)", "style": "primary"},
            {"id": "vig_secondary", "label": "Compliment Its Sweeping Form (CH Check · Heal & Domars)", "style": "secondary"},
            {"id": "vig_safe", "label": "Accept a Sterile Bandage & Wave Goodbye (+Heal & XP)", "style": "secondary"},
        ],
        "primary_attr": "intelligence",
        "primary_reward": "domars_and_curiosity",
        "secondary_attr": "charisma",
        "secondary_reward": "heal_and_xp",
        "safe_reward": "heal_and_xp",
    },
    {
        "id": "archivist_relic_auction",
        "title": "The Archivists' Lantern Bazaar",
        "terrains": ("mountains", "ruins"),
        "scene_image": "/assets/images/scenes/poi-alliance-outpost.webp",
        "speaker": "Polisher Mib",
        "speaker_role": "Velvet-Gloved Archivist Broker",
        "dialogue": (
            "Hush, hush! Behold our cave-lit shrine of chrome miracles! Show us sharp eyes for genuine "
            "Ancients-craft and we'll trade coin or whisper where a locked bunker sleeps!"
        ),
        "prose": (
            "Inside a dry limestone overhang, a dozen small hooded humanoids arrange polished toasters, "
            "copper wires, and a silent deactivated cargo robot beneath swinging oil lamps."
        ),
        "success_prose": (
            "Mib claps tiny gloved hands in delight! Recognizing {explorer} as a fellow connoisseur of "
            "pre-Collapse craft, the Archivists hand over a heavy coin purse and a secret ruin marker."
        ),
        "twist_prose": (
            "A stack of sacred hubcaps topples when {explorer} leans too close, earning a chorus of angry "
            "Archivist hisses and a flying brass candlestick before you beat a hasty retreat."
        ),
        "lore_id": "slate-archivists-temples",
        "choices": [
            {"id": "vig_primary", "label": "Appraise Their Sacred Relics (IN Check · Reveal POI & Lore)", "style": "primary"},
            {"id": "vig_secondary", "label": "Haggle Over Shiny Trinkets (CH Check · High Domars)", "style": "secondary"},
            {"id": "vig_safe", "label": "Admire the Robot Statues Quietly (+Lore & XP)", "style": "secondary"},
        ],
        "primary_attr": "intelligence",
        "primary_reward": "reveal_and_lore",
        "secondary_attr": "charisma",
        "secondary_reward": "domars_high",
        "safe_reward": "lore_and_xp",
    },
    {
        "id": "ancient_weather_tower",
        "title": "Shattered Ion Weather Spire",
        "terrains": ("mountains", "radioactive_zones"),
        "scene_image": "/assets/images/scenes/sector-cinder-ridge.webp",
        "speaker": "METEO-RELAY 08",
        "speaker_role": "Crackling Alpine Antenna Mast",
        "dialogue": (
            "BAROMETRIC WARNING: ATMOSPHERIC IONIZATION AT 410% ABOVE 2320 BASELINE. "
            "CALIBRATE DISH ARRAY TO DOWNLOAD REGIONAL SATELLITE TOPOGRAPHY."
        ),
        "prose": (
            "Perched on a windswept basalt saddle, a lattice radar tower hums with pale violet arcs. "
            "Its sealed instrument bunker still houses working pre-Collapse diagnostic gear."
        ),
        "success_prose": (
            "The dish groans around into lock and paints a crisp holographic map across the cracked glass! "
            "{explorer} pockets an intact field artifact from the technician's locker."
        ),
        "twist_prose": (
            "Static leaps off the copper grounding rod straight through {explorer}'s boot soles, numbing "
            "fingers briefly before the terminal prints a final archival weather log."
        ),
        "lore_id": "slate-tomb-security",
        "choices": [
            {"id": "vig_primary", "label": "Align the Radar Dish (IN Check · Reveal Vault & Lore)", "style": "primary"},
            {"id": "vig_secondary", "label": "Crack the Tech Locker (PS/DX Check · Relic Chance!)", "style": "secondary"},
            {"id": "vig_safe", "label": "Log Barometer Telemetry (+XP & Lore)", "style": "secondary"},
        ],
        "primary_attr": "intelligence",
        "primary_reward": "reveal_and_lore",
        "secondary_attr": "dexterity",
        "secondary_reward": "relic_and_lore",
        "safe_reward": "lore_and_xp",
    },
    {
        "id": "ironbark_signal_tree",
        "title": "The Iron-Bark Signal Canopy",
        "terrains": ("forest", "clear"),
        "scene_image": "/assets/images/scenes/sector-bramble-verge.webp",
        "speaker": "Brotherhood Trail Cache",
        "speaker_role": "Carved Infinity Mark in Mutant Oak",
        "dialogue": (
            "Carved neatly into steel-hard bark sits the infinity mark of the Brotherhood of Thought, "
            "pointing up toward a waterproof satchel wedged high in the luminous canopy."
        ),
        "prose": (
            "Shafts of amber light cut through giant mutant oaks whose metallic leaves chime softly in "
            "the breeze. Scout ribbons flutter around a concealed drop-cache left for worthy travelers."
        ),
        "success_prose": (
            "Scaling the iron-bark limbs cleanly, {explorer} retrieves a waterproof Brotherhood field drop "
            "stocked with fresh antidote vials, stamped coin, and hidden trail coordinates!"
        ),
        "twist_prose": (
            "A razor-sharp mutant seedpod snaps loose from the upper fork, grazing {explorer}'s brow on "
            "the climb down — stinging pride, though the etched Brotherhood creed sticks in memory."
        ),
        "lore_id": "slate-brotherhood-creed",
        "choices": [
            {"id": "vig_primary", "label": "Climb the Iron-Bark Trunk (DX Check · Supplies & Domars)", "style": "primary"},
            {"id": "vig_secondary", "label": "Trace the Scout Ribbon Trail (MS/IN Check · Reveal POI & Lore)", "style": "secondary"},
            {"id": "vig_safe", "label": "Rest Beneath the Canopy (+Heal & XP)", "style": "secondary"},
        ],
        "primary_attr": "dexterity",
        "primary_reward": "domars_and_supplies",
        "secondary_attr": "intelligence",
        "secondary_reward": "reveal_and_lore",
        "safe_reward": "heal_and_xp",
    },
)

VIGNETTE_BY_ID: dict[str, dict[str, Any]] = {v["id"]: v for v in WASTELAND_VIGNETTES}


def pick_wasteland_vignette(
    terrain: str,
    seen_ids: list[str] | None = None,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Pick a terrain-appropriate weird Gamma World vignette, preferring unseen ones."""
    gen = rng if rng is not None else random.Random()
    seen = set(seen_ids or [])
    matching = [v for v in WASTELAND_VIGNETTES if terrain in v["terrains"]]
    if not matching:
        matching = list(WASTELAND_VIGNETTES)
    fresh = [v for v in matching if v["id"] not in seen]
    pool = fresh or matching
    return copy.deepcopy(gen.choice(pool))


# ---------------------------------------------------------------------------
# 8. Companion Robot Radio Banter & Campfire Reflections
# ---------------------------------------------------------------------------

_COMPANION_BANTER: dict[str, dict[str, tuple[str, ...]]] = {
    "security": {
        "travel": (
            "Perimeter sweep complete. Threat index nominal, though this entire century remains statistically inadvisable.",
            "Optical locks calibrated. Keep behind my chassis if the treeline starts shooting back.",
            "Scanning buried duralloy structures. Ancient engineering holds; local wildlife remains poorly disciplined.",
            "Motion telemetry clear across 120 meters. Proceeding on escort vector.",
        ),
        "radioactive_zones": (
            "ALERT: Ambient gamma flux rising. My alloy hull does not care; your organic cells strongly advise brisk marching.",
            "Geiger telemetry ticking briskly. Recommend keeping Anti-Radiation Serum within quick-draw reach.",
        ),
        "salvage": (
            "Cataloging recovered pre-Cataclysm object. QUERY: How did the Ancients lose a war with this many baffling gadgets?",
            "Salvage mass verified. If it hums or glows, please point the business end away from my optical dome.",
        ),
        "alliance": (
            "Armed faction signatures detected. Keeping Laser Emitter at standby — smile politely while I maintain firing solutions.",
            "Cross-referencing Cryptic Alliance heraldry against corrupted pre-Collapse files. Conclusion: everyone here is eccentric.",
        ),
        "camp": (
            "Sentry subroutines active until Dawn. Rest well, {explorer}; nothing enters perimeter unannounced.",
            "Running overnight hull diagnostics and archiving sector telemetry. Wake cycle set for first light.",
        ),
        "combat": (
            "Targeting matrix locked! Engaging hostile silhouette on priority vector!",
            "Energy screen holding — hold the flank, {explorer}, I have line of fire!",
        ),
    },
    "medical_recon": {
        "travel": (
            "Biometric link steady, {explorer}. Heart rate admirable; local pollen count deeply suspicious.",
            "Long-range sensor mast sweeping two hexes out. I have flagged every crater and loose stone ahead.",
            "Mapping terrain topology. Please refrain from poking glowing mushrooms without gloves.",
        ),
        "radioactive_zones": (
            "CAUTION! Elevated isotope signatures detected! Keep exposure brief — my medical bay prefers boring evenings.",
            "Dosimeter warning active. Logging cellular baseline in case of seven-day mutagenic drift.",
        ),
        "salvage": (
            "Fascinating pre-Cataclysm specimen! Clean the seals carefully before powering any unlabeled tubes.",
            "Telemetry archived. Even humble Ancient curiosities fetch splendid domars back at Haven Outpost.",
        ),
        "alliance": (
            "Detecting elevated pulse rates among nearby envoys. Diplomatic tone strongly advised for optimal vitality.",
            "Scanning faction insignia. Note: some wasteland orders worship machines — I shall try to look dignified.",
        ),
        "camp": (
            "Applying sterile field dressings and monitoring night vitals. Expect optimal 2d6 overnight recovery.",
            "Perimeter radar silent. Playing low-volume pre-Collapse lullaby static — purely for sleep hygiene.",
        ),
        "combat": (
            "Triage priority: neutralize threat before additional lacerations occur!",
            "Sensor targeting engaged — aiming for non-vital... actually, aiming to end this fast!",
        ),
    },
    "utility": {
        "travel": (
            "Treads humming smooth! Point me at a jammed hatch or a scrap pile, boss.",
            "Claw actuators oiled and ready. Sure beats hauling freight in the old warehouse!",
            "Still plenty of good duralloy buried out here if you know where to pry.",
        ),
        "radioactive_zones": (
            "Whoa, sparks are dancing right off my bumper! Let's grab what's shiny and roll out!",
            "Paint's tingling a bit, boss — good thing my chassis is rated for foundry work.",
        ),
        "salvage": (
            "Aha! Now THAT is prime salvage! Old Rustjaw back at Haven is gonna flip his wrench over this.",
            "Careful with the rusty latches — let my hydraulic claw pop the lid!",
        ),
        "alliance": (
            "Fancy banners up ahead! Hope they're the paying kind and not the smash-the-robots kind.",
            "Keeping my vibrosaw tucked polite-like while you do the talking, {explorer}.",
        ),
        "camp": (
            "Campfire's crackling nice. I'll keep watch on low-power idle while you catch some shut-eye.",
            "Nothing beats a quiet night under mutant stars after a solid day's haul.",
        ),
        "combat": (
            "Nobody dents MY explorer! Spinning up the vibrosaw!",
            "Front bumper coming through — stand back, {explorer}!",
        ),
    },
}


def generate_companion_banter(
    character: CharacterSheet,
    context: str = "travel",
    *,
    terrain: str = "clear",
    rng: random.Random | None = None,
) -> dict[str, str] | None:
    """Return ``{speaker, role, line, portrait_url}`` radio chatter if an active companion robot exists."""
    robot = get_active_companion_robot(character)
    if robot is None:
        return None
    gen = rng if rng is not None else random.Random()
    tier = str(robot.get("tier") or "utility").strip().lower()
    if tier not in _COMPANION_BANTER:
        tier = "security" if "security" in str(robot.get("classification", "")).lower() else "utility"

    bank_key = "radioactive_zones" if (context == "travel" and terrain == "radioactive_zones") else context
    tier_bank = _COMPANION_BANTER[tier]
    lines = tier_bank.get(bank_key) or tier_bank["travel"]
    line = gen.choice(lines).format(explorer=character.name or "Explorer")

    portrait = str(robot.get("image_url") or "")
    if not portrait or portrait.endswith("workshop-hero.webp"):
        portrait = {
            "security": "/assets/images/robots/companion-security.webp",
            "medical_recon": "/assets/images/robots/companion-medical-recon.webp",
        }.get(tier, "/assets/images/robots/companion-utility.webp")

    return {
        "speaker": str(robot.get("name") or "Companion Unit"),
        "role": str(robot.get("classification") or "Companion Robot"),
        "line": line,
        "portrait_url": portrait,
    }


def generate_campfire_reflection(
    character: CharacterSheet,
    sector_name: str,
    terrain: str,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Generate an immersive campfire roleplay reflection grounded in the explorer's identity."""
    gen = rng if rng is not None else random.Random()
    explorer = character.name or "Explorer"
    ctype = character.character_type.value
    muts = [m.name for m in (*character.physical_mutations, *character.mental_mutations) if not m.is_defect]
    defects = [m.name for m in (*character.physical_mutations, *character.mental_mutations) if m.is_defect]

    fragments: list[str] = []
    if muts:
        picked_mut = gen.choice(muts)
        fragments.append(
            f"By the sheltered embers in {sector_name}, {explorer} tests the quiet hum of {picked_mut}, "
            "grateful for every strange edge 2471 handed down."
        )
    elif character.character_type == CharacterType.PSH:
        fragments.append(
            f"Staring up at constellations that no longer match Ancient star-charts, {explorer} cleans "
            "scavenged steel — a Pure Strain survivor walking through a world remade by fire."
        )
    else:
        species = character.base_animal_species or ctype
        fragments.append(
            f"Wrapped against the wasteland chill, {explorer} ({species}) listens to distant calls across "
            f"{sector_name}, reading the night wind like an old frontier map."
        )

    if defects:
        echo = defect_flavor_echo(character, rng=gen)
        if echo:
            fragments.append(echo)

    if character.backstory.strip():
        snippet = character.backstory.strip().split(".")[0][:140].strip()
        if snippet:
            fragments.append(f"Memories of the road that brought them here surface quietly: \"{snippet}.\"")

    banter = generate_companion_banter(character, "camp", terrain=terrain, rng=gen)
    return {
        "title": f"Campfire Watch · {explorer}",
        "reflection": " ".join(fragments),
        "companion_banter": banter,
    }


# ---------------------------------------------------------------------------
# 9. Living Haven Outpost Hub: NPCs, Rumors, Contracts, Supplies & Curiosities
# ---------------------------------------------------------------------------

HAVEN_NPCS: tuple[dict[str, Any], ...] = (
    {
        "id": "shaman-orla",
        "short_id": "orla",
        "name": "Shaman Orla",
        "role": "Village Elder & Keeper of Old Tales",
        "glyph": "✦",
        "portrait_url": "/assets/images/npcs/orla.png",
        "greetings": (
            "The embers whispered you'd return with dust on your cloak, {explorer}. Sit — the Black Years grow shorter whenever bold scouts map the Death Lands.",
            "Good iron and steady eyes, {explorer}. Tell me what weird relic hums in your pack today, and I'll share an old story from before the fire.",
            "Mind the glow-craters after dusk, {explorer}. Even tough {ctype} blood remembers the seven-day fever.",
        ),
        "rumor_hint": "Shares free oral lore (1 chronicle per day/run) and whispers where untouched ruins sleep.",
    },
    {
        "id": "old-rustjaw",
        "short_id": "rustjaw",
        "name": "Old Rustjaw",
        "role": "Curiosity Appraiser & Scrap Baron",
        "glyph": "⚙",
        "portrait_url": "/assets/images/npcs/rustjaw.png",
        "greetings": (
            "Ha! Don't tell me you threw away a perfectly good pre-Collapse toaster, {explorer}! Bring me your weirdest ruin curiosities — I pay honest domars!",
            "Got brass nameplates? Musical tubes? Shiny Ancient boxes nobody understands? Lay 'em on my crate, {explorer}!",
            "The Archivists go wild for shiny old-world kitchenware, {explorer}. Help me stock my stall and we both eat well!",
        ),
        "rumor_hint": "Appraises and buys weird 1978 salvage curiosities (individually or all at once!) for crisp Domars.",
    },
    {
        "id": "master-tilda",
        "short_id": "tilda",
        "name": "Caravan Master Tilda",
        "role": "Rumor Broker & Bounty Quartermaster",
        "glyph": "⚑",
        "portrait_url": "/assets/images/npcs/tilda.png",
        "greetings": (
            "My riders just limped in off the duralloy overpass, {explorer}. For 15 domars I'll pin a live Vault, Bunker, or Alliance coordinate right onto your chart.",
            "Want steady coin on top of salvage, {explorer}? Check my Sector Contract board before you march past the stockade.",
            "Cryptic Alliances have been flashing lanterns out past the second ring. Keep your eyes peeled and your trade smile sharp.",
        ),
        "rumor_hint": "Sells live map rumors (revealing hidden hexes!) and pays Sector Contracts.",
    },
    {
        "id": "doc-vex",
        "short_id": "doc_vex",
        "name": "Doc Vex & Cog",
        "role": "Field Apothecary & Robot Tinker",
        "glyph": "✚",
        "portrait_url": "/assets/images/npcs/doc_vex.png",
        "greetings": (
            "Still breathing and mostly the right color! Need Field Antidotes, Anti-Radiation Serum, or fresh weld-plates for a companion chassis, {explorer}?",
            "Listen to Doc Vex: a two-round poison window is no joke out in the brambles. Never step past the gate without an Antidote or Medi-Kit!",
            "My wrench-arm Cog can patch a dented Security Escort faster than a Rejuv-Chamber blinks. Just bring domars!",
        ),
        "rumor_hint": "Heals wounds, stocks wasteland meds, and recruits or repairs Companion Robots.",
    },
)

_HAVEN_NPC_ALIASES: dict[str, str] = {
    "shaman-orla": "shaman-orla",
    "orla": "shaman-orla",
    "old-rustjaw": "old-rustjaw",
    "rustjaw": "old-rustjaw",
    "master-tilda": "master-tilda",
    "tilda": "master-tilda",
    "doc-vex": "doc-vex",
    "doc_vex": "doc-vex",
    "vex": "doc-vex",
}


def resolve_haven_npc(npc_id: str | None) -> dict[str, Any]:
    """Resolve either full ID ('shaman-orla') or short ID ('orla') to a Haven NPC profile."""
    key = str(npc_id or "").strip().lower()
    canonical = _HAVEN_NPC_ALIASES.get(key, "shaman-orla")
    for npc in HAVEN_NPCS:
        if npc["id"] == canonical:
            return npc
    return HAVEN_NPCS[0]


def build_npc_contextual_greeting(
    npc: dict[str, Any],
    character: CharacterSheet,
    *,
    expedition: dict[str, Any] | None = None,
    rng: random.Random | None = None,
) -> str:
    """Build a living Haven NPC greeting reacting to homecoming debrief, wounds, companion, species, titles, & rep."""
    gen = rng if rng is not None else random.Random()
    explorer = character.name or "Explorer"
    ctype = character.character_type.value
    species = (character.base_animal_species or "").strip()
    npc_id = str(npc["id"])
    haven_state = character.haven_state if isinstance(character.haven_state, dict) else {}
    debrief = haven_state.get("last_debrief") if isinstance(haven_state.get("last_debrief"), dict) else None
    fresh_debrief = debrief if (debrief and not debrief.get("acknowledged", False)) else None
    robot = get_active_companion_robot(character)
    robot_name = str(robot.get("name") or "that alloy escort") if robot else ""
    hp_ratio = (character.current_hp / max(1, character.max_hp))
    has_hazards = bool(character.active_hazards)
    unid_count = sum(
        item.quantity
        for item in character.inventory
        if item.quantity > 0
        and (
            item.name.strip().lower().startswith("unidentified ancient relic")
            or ("unidentified" in item.name.lower() and "relic" in item.name.lower())
        )
    )
    titles = list(character.explorer_titles or [])
    muts = [m.name for m in (*character.physical_mutations, *character.mental_mutations) if not m.is_defect]

    # Top faction relationship if notable (strictly inside an active campaign)
    in_campaign = has_active_campaign(character)
    rep_items = list(get_campaign_faction_reputation(character).items()) if in_campaign else []
    top_faction = max(rep_items, key=lambda kv: abs(kv[1]), default=None)

    if npc_id == "doc-vex":
        if character.current_hp <= 0 or has_hazards:
            return (
                f"Sit down NOW, {explorer}! Cog, warm the triage lamps — we've got bruises, toxins, or fallout "
                "to patch before you even look at the frontier gate again!"
            )
        if hp_ratio < 0.75:
            return (
                f"Rough haul out there, {explorer} ({character.current_hp}/{character.max_hp} HP)! "
                "Take a bunk by my clinic stove and let Doc Vex stitch you back to fighting trim."
            )
        if robot is not None:
            miss_hp = max(0, int(robot.get("max_hp") or 0) - int(robot.get("current_hp") or 0))
            if miss_hp > 0:
                return (
                    f"Good to see you whole, {explorer} — though {robot_name} looks like it chewed a warbot! "
                    "Cog's got fresh duralloy plates ready whenever you want repairs."
                )
            return (
                f"{robot_name}'s chassis is purring smoothly, {explorer}! Stock up on Field Antidotes "
                "and Anti-Radiation Serum before you head back past the palisade."
            )
        if fresh_debrief and fresh_debrief.get("objective_completed"):
            return (
                f"Back from cracking {fresh_debrief.get('sector_name', 'the Vault')} in one piece, {explorer}! "
                "If you're heading deeper next run, let Cog weld you a Companion Robot right here in the bay!"
            )

    if npc_id == "old-rustjaw":
        cur_count = sum(
            1 for item in character.inventory
            if item.quantity > 0 and appraise_curiosity_item(item.name, item.notes) is not None
        )
        if cur_count >= 2:
            return (
                f"Aha! I can hear {cur_count} weird pre-Collapse trinkets clinking in your pack from ten paces, {explorer}! "
                "Drop 'em on my crate and I'll count out crisp Haven domars!"
            )
        if unid_count > 0:
            return (
                f"Whoa — steady hands, {explorer}! That humming mystery relic in your sack isn't scrap — "
                "take it over to the Artifact Bench before you accidentally vaporize my stall!"
            )
        if fresh_debrief and fresh_debrief.get("objective_completed"):
            return (
                f"Word's already flying down Market Row that you breached {fresh_debrief.get('sector_name', 'the Vault')}, "
                f"{explorer}! Show Old Rustjaw whatever pre-Collapse oddities fell out of the lockers!"
            )
        if robot is not None:
            return (
                f"Hah! Don't worry, {explorer} — I promise not to slip {robot_name} into my spare-parts bin "
                "while you browse my salvage table!"
            )

    if npc_id == "master-tilda":
        if fresh_debrief and fresh_debrief.get("objective_completed"):
            return (
                f"Fine work conquering {fresh_debrief.get('sector_name', 'the sector')}, {explorer}! "
                "My outriders have fresh charts pinned to the board whenever you're ready to strike another Deadzone."
            )
        if fresh_debrief and not fresh_debrief.get("objective_completed"):
            return (
                f"Smart scout knows when to haul loot home from {fresh_debrief.get('sector_name', 'the waste')}, {explorer}. "
                "Rest up, upgrade your kit, and pick a fresh sector chart when you're itching for the trail."
            )
        if top_faction and abs(top_faction[1]) >= 15:
            fname = top_faction[0].replace("-", " ").title()
            stance = "singing your praises" if top_faction[1] > 0 else "asking pointed questions about you"
            return (
                f"Caravan runners say {fname} agents have been {stance} along the overpass, {explorer}. "
                "Keep your trade smile sharp and check my contract board."
            )
        if titles:
            return (
                f"Here comes {explorer}, '{titles[0]}' of the frontier! "
                "Need live Vault bearings or a paying Sector Contract before you step out?"
            )
        if not in_campaign:
            return (
                f"Ready to sign the frontier charter, {explorer}? Start a solo campaign when you want "
                "my outriders pinning live Vault bearings and Cryptic Alliance wires to your chart."
            )

    if npc_id == "shaman-orla":
        if fresh_debrief and fresh_debrief.get("objective_completed"):
            return (
                f"The hearth-sparks danced high tonight, {explorer} — breaching {fresh_debrief.get('sector_name', 'the Vault')} "
                "pulls our little world one league closer to ending the Black Years!"
            )
        if unid_count > 0:
            return (
                f"The Ancients whisper from your pack, {explorer}. You carry {unid_count} sealed relic(s) — "
                "study them calmly at the Artifact Bench before waking their sleeping fire."
            )
        if species:
            return (
                f"Welcome beside the fire, {explorer} of {species} kin. "
                "In 2471, keen instincts and clear minds outlast every crumbling tower of the Ancients."
            )
        if muts:
            return (
                f"I feel the quiet resonance of {muts[0]} as you step near the hearth, {explorer}. "
                "Sit a spell — I still hold chronicles from the Golden Age and the Shadow Years."
            )

    base = gen.choice(npc["greetings"]).format(explorer=explorer, ctype=ctype)
    if expedition and isinstance(expedition.get("weather"), dict):
        w_label = str(expedition["weather"].get("label") or "")
        if w_label and w_label != "Clear Fallout Sky":
            return f"{base} Mind the {w_label} rolling across the sector."
    return base


def build_frontier_bulletin(
    data: GameData,
    character: CharacterSheet,
    *,
    expedition: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    """Build 2-3 dynamic 2471 world news bulletins reacting to the explorer's deeds & standing."""
    del data
    items: list[dict[str, str]] = []
    explorer = character.name or "Explorer"
    in_campaign = has_active_campaign(character)
    if not in_campaign:
        return [
            {
                "tag": "CAMPAIGN CHARTER",
                "headline": "Begin The 2471 Apocalypse Signal",
                "detail": (
                    f"Haven Outpost awaits {explorer}'s charter. Start a solo campaign to open the five "
                    "districts, track Cryptic Alliance standings, and deploy into the frontier."
                ),
            },
            {
                "tag": "FREE EXPLORER",
                "headline": "Inspect Gear & Roster Before Departure",
                "detail": (
                    "Attributes, mutations, Domars, pack gear, and your Companion Robot remain permanently "
                    "saved on your explorer sheet between campaigns."
                ),
            },
        ]
    completed = list(character.completed_sectors or [])
    titles = list(character.explorer_titles or [])
    rep_map = get_campaign_faction_reputation(character)
    spine_status = get_campaign_spine_status(character)
    if spine_status is not None:
        epilogue = spine_status.get("epilogue")
        if spine_status.get("finale_completed") and isinstance(epilogue, dict):
            items.append(
                {
                    "tag": "CAMPAIGN EPILOGUE",
                    "headline": str(epilogue.get("headline") or "Campaign Complete"),
                    "detail": (
                        f"{epilogue.get('victor_title', 'Victor')} — {epilogue.get('title', '')}"
                    ).strip(" —"),
                }
            )
        elif spine_status.get("finale_vault_cleared"):
            items.append(
                {
                    "tag": "FINALE READY",
                    "headline": "The Apocalypse Core Awaits Your Decision",
                    "detail": "Resolve your 3-way Campaign Finale choice to seal the fate of 2471 AD.",
                }
            )
        elif int(spine_status.get("act") or 1) == 4 and spine_status.get("omega_clearance"):
            items.append(
                {
                    "tag": "ACT IV · FINALE",
                    "headline": "Starport Omega Unlocked: The Apocalypse Core",
                    "detail": "Omega Clearance is forged. Deploy to Starport Omega Deadzone to breach the Core.",
                }
            )
        elif int(spine_status.get("act") or 1) == 3:
            items.append(
                {
                    "tag": "ACT III · CONVERGENCE",
                    "headline": "The 2322 Signal Points to Starport Omega",
                    "detail": "Forge Omega Clearance at Haven via Patron Alliance, Haven Coalition, or Clock Sabotage.",
                }
            )

    if completed:
        latest = completed[-1]
        sec = str(latest.get("sector_name") or "the outer waste")
        if latest.get("objective_completed"):
            items.append(
                {
                    "tag": "FRONTIER DISPATCH",
                    "headline": f"Vault Seal Broken in {sec}!",
                    "detail": (
                        f"Caravan runners carry word that {explorer} breached the Ancient Vault of {sec}, "
                        "drawing fresh Archivist traders and curious scouts toward Haven Outpost."
                    ),
                }
            )
        else:
            items.append(
                {
                    "tag": "SCOUT REPORT",
                    "headline": f"Fresh Trail Charts from {sec}",
                    "detail": (
                        f"{explorer}'s recent expedition across {sec} updated Haven's outer-ring maps "
                        "with newly logged landmarks and salvage bearings."
                    ),
                }
            )
    else:
        items.append(
            {
                "tag": "HAVEN NOTICE",
                "headline": "Eight Frontier Sectors Open for Charter",
                "detail": (
                    "Caravan Master Tilda has posted fresh bounty contracts from Sector 7 to Starport Omega Deadzone. "
                    "Equip up at the stockade gate before venturing beyond the first ring."
                ),
            }
        )

    if rep_map:
        top_aid, top_score = max(rep_map.items(), key=lambda kv: abs(kv[1]))
        fname = top_aid.replace("-", " ").title()
        if top_score >= 15:
            items.append(
                {
                    "tag": "CRYPTIC WIRE",
                    "headline": f"{fname} Envoys Watch the Road",
                    "detail": (
                        f"Your {standing_label_for_score(top_score)} reputation ({top_score:+d}) with {fname} "
                        "opens warmer parley and richer trade along their hidden trail posts."
                    ),
                }
            )
        elif top_score <= -15:
            items.append(
                {
                    "tag": "FACTION ALERT",
                    "headline": f"{fname} Patrols Mark Your Trail",
                    "detail": (
                        f"Word of friction with {fname} ({top_score:+d}) has spread past the duralloy overpass — "
                        "keep blasters charged when sighting their banners."
                    ),
                }
            )

    clocks = get_faction_clocks_view(character)
    completed_clocks = [c for c in clocks if c["status"] == "completed"]
    red_siren_clocks = [
        c for c in completed_clocks if c.get("alignment") in ("hostile", "ambitious")
    ]
    active_clocks = [c for c in clocks if c["status"] == "active"]
    if red_siren_clocks:
        siren_c = red_siren_clocks[0]
        items.insert(
            0,
            {
                "tag": "RED SIREN",
                "headline": f"Imminent Siege: {siren_c['label']} (6/6)",
                "detail": (
                    f"{siren_c['effect_summary']} Launch a Haven Defense Siege from Broken Spindle!"
                ),
            },
        )
    elif completed_clocks:
        top_c = completed_clocks[0]
        items.append(
            {
                "tag": "FACTION CLOCK",
                "headline": f"{top_c['label']} Completed (6/6)",
                "detail": str(top_c["effect_summary"]),
            }
        )
    elif active_clocks:
        top_c = max(active_clocks, key=lambda c: int(c["segments"]))
        items.append(
            {
                "tag": "RELAY THREAT",
                "headline": f"{top_c['label']} ({top_c['segments']}/{top_c['max_segments']})",
                "detail": str(top_c["effect_summary"]),
            }
        )

    nemeses = get_campaign_nemeses_view(character)
    hot_nemeses = [
        n
        for n in nemeses
        if n.get("status") in ("scarred", "vendetta") or int(n.get("grudge_level") or 0) >= 1
    ]
    if hot_nemeses:
        top_n = max(hot_nemeses, key=lambda n: (int(n.get("grudge_level") or 0), int(n.get("bounty_domars") or 0)))
        items.append(
            {
                "tag": "NEMESIS VENDETTA" if int(top_n.get("grudge_level") or 0) >= 2 else "BOUNTY WATCH",
                "headline": f"{top_n['display_name']} ({top_n['bounty_domars']}D)",
                "detail": (
                    f"{top_n['grudge_label']} · Sighted in {top_n['current_sector_name']}. {top_n['taunt_line']}"
                ),
            }
        )

    frontier_view = get_frontier_memory_view(character)
    if frontier_view["world_events"]:
        latest_ev = frontier_view["world_events"][-1]
        items.append(
            {
                "tag": str(latest_ev.get("tag") or "FRONTIER EVENT"),
                "headline": str(latest_ev.get("headline") or "Frontier Shift"),
                "detail": str(latest_ev.get("detail") or ""),
            }
        )

    active_camp = get_active_campaign(character)
    if active_camp is not None:
        prosperity = active_camp.get("haven_prosperity") or compute_haven_prosperity({})
        if int(prosperity.get("tier") or 0) >= 1:
            items.append(
                {
                    "tag": "HAVEN PROSPERITY",
                    "headline": f"Haven Stands as {prosperity['label']} (Tier {prosperity['tier']})",
                    "detail": (
                        f"{prosperity['total_ranks']}/{prosperity.get('max_ranks', 15)} facility ranks built "
                        "across Haven's five outpost wings."
                    ),
                }
            )

    if expedition and isinstance(expedition.get("weather"), dict):
        w = expedition["weather"]
        items.append(
            {
                "tag": "WEATHER WATCH",
                "headline": f"{w.get('glyph', '☀')} {w.get('label', 'Clear Fallout Sky')} Over {expedition.get('sector_name', 'Sector')}",
                "detail": str(w.get("hint") or w.get("atmosphere") or "Frontier skies hold steady."),
            }
        )
    elif titles:
        items.append(
            {
                "tag": "HEARTH LEGEND",
                "headline": f"Known Across 2471 as '{titles[-1]}'",
                "detail": (
                    f"{len(get_unlocked_lore_ids(character))}/{len(LORE_CODEX)} Ancient Data-Slates archived in "
                    f"{explorer}'s chronicle; {len(completed)} sector run(s) logged."
                ),
            }
        )
    else:
        items.append(
            {
                "tag": "WHISPER FROM 2322",
                "headline": "Mech-Land Harvesters Still Hum at Dusk",
                "detail": (
                    "Outriders report glowing golden corn and blinking 2321 transit kiosks out past the second ring — "
                    "and rumors of an uncracked Ancient Vault spire waiting for a bold scout."
                ),
            }
        )

    return items[:4]


HAVEN_SUPPLIES: tuple[dict[str, Any], ...] = (
    {
        "id": "field-antidote",
        "name": "Field Antidote",
        "cost_domars": 18,
        "notes": "Wasteland emergency antitoxin for 1978 2-round poison windows.",
        "desc": "Emergency antitoxin for 1978 2-round poison windows.",
    },
    {
        "id": "medi-kit",
        "name": "Medi-Kit",
        "cost_domars": 35,
        "notes": "Pre-Cataclysm trauma pack (restores 3d6 HP in combat or medical bay).",
        "desc": "Restores 3d6 HP on demand in Combat or Medical Bay.",
    },
    {
        "id": "anti-radiation-serum",
        "name": "Anti-Radiation Serum",
        "cost_domars": 45,
        "notes": "Ancient isotope chelator negating radiation exposure.",
        "desc": "Blocks incoming radiation burn & defects in Deathlands.",
    },
    {
        "id": "cur-in-dose",
        "name": "Cur-In Dose",
        "cost_domars": 65,
        "notes": "Pre-Cataclysm universal poison cure (100% cure, 0 damage).",
        "desc": "100% instant cure against any lethal poison intensity.",
    },
    {
        "id": "trail-rations",
        "name": "Trail Rations",
        "cost_domars": 8,
        "notes": "Preserved wasteland travel rations (1 day).",
        "desc": "Sturdy Mech-Land canned provisions for the road.",
    },
    {
        "id": "ammo-clip",
        "name": "Ammo Clip",
        "cost_domars": 15,
        "notes": "Standard slug & projectile reload clip for unpowered ranged weapons.",
        "desc": "Standard slug & projectile reload clip for unpowered ranged weapons.",
    },
    {
        "id": "chemical-energy-cell",
        "name": "Chemical Energy Cell",
        "cost_domars": 25,
        "notes": "Single-use 1978 power cell recharging powered weapons or robot energy screens.",
        "desc": "Single-use 1978 power cell recharging powered weapons or robot energy screens.",
    },
    {
        "id": "alcohol-fuel-canister",
        "name": "Alcohol Fuel Canister",
        "cost_domars": 14,
        "notes": "Refined wasteland alcohol fuel (+4 fuel for combustion & frontier Motor Pool rigs).",
        "desc": "Refined wasteland alcohol fuel (+4 fuel for combustion & frontier Motor Pool rigs).",
    },
)

_CURIOSITY_APPRAISALS: tuple[tuple[str, int, str], ...] = (
    ("savage dictator", 95, "Old Rustjaw drops his wrench! 'A solid duralloy starship model?! The Restorationists will fight a duel for this centerpiece!'"),
    ("gold crown", 85, "Rustjaw bites the rim and grins wide. 'Real Ancient gold and jewels — even missing a stone, a river-city chief will pay handsomely!'"),
    ("martian snovi", 50, "Rustjaw pinches his nose! 'Whoa — #303 Martian Snovi! Smells like swamp rot, though bold mutants swear eating it can toughen bone... or wreck your gut!'"),
    ("diamond", 55, "Rustjaw's goggles fog up. 'Real pre-Collapse sparkle-stone! Cleanest cut I've seen in ten winters!'"),
    ("lead plates", 65, "Rustjaw knocks on the hinged cart sides. 'Radiation-shielded cargo plates! Caravan masters pay top domars for lead-lined rigs!'"),
    ("liquid duralloy", 60, "Rustjaw handles the sealed tin gingerly. 'Unset liquid duralloy! Patch a fortress gate or seal a bunker hatch — pure gold!'"),
    ("four-handed sword", 58, "Rustjaw hefts the gleaming four-grip blade. 'Orlen-forged steel! Every mutant mercenary in the sector will bid on this!'"),
    ("swiss infantry sabre", 48, "Rustjaw whistles down the polished fuller. 'An antique 1859 cavalry blade! Fine balanced steel!'"),
    ("samurai sword", 44, "Rustjaw runs a careful thumb beside the keen edge. 'Old-world folded steel! Slap a fresh leather wrap on that tang and she'll slice armor!'"),
    ("inanimator", 42, "Rustjaw blinks twice. 'A 3-dimensional-animate-inanimator?! Nobody knows what it does, which makes it priceless!'"),
    ("vetkon", 38, "Rustjaw handles the glowing tubes gingerly. 'Still holds charges! Restorationist scholars crave weird lab glass!'"),
    ("radiation intensity indicator", 45, "Rustjaw taps the ticking dial! 'A working pocket Geiger counter! Keep it or sell it — every Deathland scout dreams of one!'"),
    ("time capsule", 46, "Rustjaw wipes sweat off his forehead. 'Had me sweating like it was a neutron bomb! A 2076 time capsule — Archivists adore sealed history!'"),
    ("tsr hobbies", 40, "Rustjaw polishes the pewter buckle. 'Cryptic runes reading T-S-R! Must be the emblem of an ancient wizards' guild!'"),
    ("military medals", 42, "Rustjaw jingles the velvet tray. 'Pre-Collapse war ribbons! Tribal chieftains love pinning shiny honors across their cloaks!'"),
    ("mickey mouse", 36, "Rustjaw holds the celluloid strip to his lantern. 'A silver reel of the sacred rodent trickster! Rare Golden Age relic!'"),
    ("slot machine", 38, "Rustjaw pulls the chrome lever with a delighted clatter! 'A one-armed fortune shrine! Haven's cantina will pay double!'"),
    ("vending", 34, "Rustjaw taps the faded glass. 'An altar of bottled nectar! The Archivists will pay double for this shell!'"),
    ("saxophone", 32, "Rustjaw blows a booming brass honk that startles three chickens! 'A war-horn of the Ancients! Worth every domar!'"),
    ("binoculars", 34, "Rustjaw peers out toward the overpass. 'Clean twin-lenses! Scouts pay crisp coin to spot raiders a league off!'"),
    ("pleasure globe", 35, "Rustjaw's eyebrows shoot up as he grips the smooth sphere. 'Whoa — steady there! Village nobles pay a fortune for Ancient comfort-orbs!'"),
    ("moonflier", 34, "Rustjaw marvels at the gleaming tune-up kit. 'Chrysler-General 407 spark-coils! Tinkers will strip every brass nut out of this box!'"),
    ("chemical explosive", 36, "Rustjaw backs up two steps fast! 'No fuses? Good — keep it far from my brazier! Demolition crews pay well for soft-pack charge!'"),
    ("fire extinguisher", 28, "Rustjaw hefts the red cylinder. 'Pressurized foam-blaster! Handy when plasma fire catches a thatch roof!'"),
    ("duralloy", 28, "Rustjaw raps his knuckles on the alloy. 'Pure duralloy! Won't dent if a Brutorz sits on it!'"),
    ("mygnyl chorts", 32, "Rustjaw peeks into the fresh plastic packets. 'Still sealed Mygnyl Chorts! Nobody remembers the recipe, yet caravan beasts go crazy for 'em!'"),
    ("breen/gola", 30, "Rustjaw inspects the five-forked duralloy tool. 'Missing one tine, still the weirdest ceremonial scepter I've seen all season!'"),
    ("lead figurines", 28, "Rustjaw lines up the tiny painted warriors on his crate. 'Miniature tin armies of the Ancients! Chieftains use 'em to plan raids!'"),
    ("stained glass", 32, "Rustjaw holds the circular pane to the amber sun. 'Intact cathedral glass! Any river-city temple will treasure this!'"),
    ("microwave", 26, "Old Rustjaw whistles! 'An Ancient warming-box! The village chief's gonna store ceremonial jerky in this!'"),
    ("brass nameplate", 24, "'Chairman of the Board!' Rustjaw salutes. 'A sacred chieftain's badge — I know a tribal elder who'll wear this on his helmet!'"),
    ("detractor", 24, "Rustjaw squints at the leaky casing. 'Retractable detractors — classic pre-Collapse mystery hardware!'"),
    ("calculator", 26, "Rustjaw taps the tiny rubber buttons. 'A pocket thinking-slate! Needs power cells, yet scribes swear it counts faster than ten elders!'"),
    ("compass", 28, "Rustjaw watches the red needle swing true. 'A pristine Ancient wayfinder! Every frontier scout wants one on their belt!'"),
    ("television", 25, "Rustjaw knocks on the pocket glass screen. 'A tiny picture-window of the Ancients! Even dark, it looks wondrous on a shaman's shelf!'"),
    ("cuckoo clock", 26, "Rustjaw opens the carved wooden door. 'A miniature mechanical bird-shrine! Missing weights, still a beauty!'"),
    ("jerrycan", 28, "Rustjaw sloshes the heavy red can. 'High-octane petrol! Rare as rain in the alkali waste!'"),
    ("sunglasses", 26, "Rustjaw slips the dark lenses over his goggles. 'Pure frontier cool — cuts desert glare right in half!'"),
    ("locket", 22, "Rustjaw clicks the tiny brass clasp softly. 'Two ghosts from before the fire smiling inside... folks still treasure old memories.'"),
    ("coffee cup", 22, "Rustjaw squints at the fused portrait on the mug. 'Director of Genetic Security! Even chipped, Pure Strain collectors will haggle over this!'"),
    ("copper wire", 26, "Rustjaw hefts the gleaming spool. 'Clean double-zero copper! Every tinker and settlement electrician needs wire!'"),
    ("shotgun", 30, "Rustjaw peers down the clogged bore. 'Give Cog an hour with a drill-rod and this old boom-tube will bark again!'"),
    ("slugs", 28, "Rustjaw rattles the plastic ammo box. 'Clean .17 cal clips! Pistoleros pay prompt coin for dry rounds!'"),
    ("cartridges", 26, "Rustjaw whistles at the heavy brass shells. 'Half-inch Ancient cannon-teeth! Heavy brass alone fetches prime domars!'"),
    ("battery", 22, "Rustjaw checks the terminals. 'Even drained, clean lead and alloy plates are worth good coin to Tinkers!'"),
    ("wrench", 22, "Rustjaw spins the adjustable jaws approvingly. 'Pre-Collapse chrome vanadium! Never strips a bolt!'"),
    ("stopwatch", 24, "Rustjaw listens to the crisp mechanical tick. 'Measures heartbeats to the tenth! Racing clans love these!'"),
    ("laser optics projector", 26, "Rustjaw grins at the prism lenses. 'An Ancient light-show lantern! Wait till the village sees rainbow beams at harvest!'"),
    ("sempila", 24, "Rustjaw holds the humming TS-3 module to his ear. 'Barely audible, yet definitely pre-Collapse voiceware!'"),
    ("dog whistle", 18, "Rustjaw puffs silently and three camp hounds perk their ears. 'Ghost-horn for mutant trackers! Nifty!'"),
    ("bicycle pump", 20, "Rustjaw pumps a brisk puff of air across his beard. 'Handy bellows for a tinker's forge!'"),
    ("movie camera", 18, "Rustjaw peers through the cracked lens. 'Busted moving-picture box — still packed with fine brass gears inside!'"),
    ("stamp machine", 18, "Rustjaw cranks the rusty lever. 'An Ancient sealing press! Village clerks love stamping official passes!'"),
    ("pencil sharpener", 18, "Rustjaw cranks the tiny steel gears in awe. 'A precision dart-whittler of the Ancients!'"),
    ("soap", 16, "Rustjaw sniffs deeply. 'Smells like ancient lilac rain! Luxury barter for river-city traders!'"),
    ("parking meter", 20, "Rustjaw taps the red flag behind the glass. 'A silver toll-totem of the old highways! Makes a grand tavern post!'"),
    ("alarm clock", 16, "Rustjaw winds the tiny brass bell until it rattles. 'Fine watch-springs inside — always worth coin!'"),
    ("wristwatch", 16, "Rustjaw loops the band over his thumb. 'Tiny wrist-chronometer — traders wear 'em as status rings even stopped!'"),
    ("typewriter", 18, "Rustjaw clacks a jammed key. 'Broken word-hammer, still packed with good springs and steel bars!'"),
    ("scissors", 18, "Rustjaw snips a scrap of canvas cleanly. 'Sharp as 2320! Every tailor and medic needs good shears!'"),
    ("suitcase", 24, "Rustjaw pops the rusty latches on the synthetic furs. 'Moth-proof Ancient finery! Warm as rakox wool!'"),
    ("cedar chest", 28, "Rustjaw lifts the fragrant lid. 'Late 21st-century finery! River-city merchants pay richly for intact cloth!'"),
    ("hallucination pills", 30, "Rustjaw lowers his voice. 'Sealed dream-tablets! Certain bold caravaneers trade steep coin for four hours of painted skies!'"),
    ("sauerkraut", 14, "Rustjaw pushes the bulging rusted can back gently. 'Whoa — spoiled tin! Intensity 10 belly-rot inside, though alchemists buy toxic cans!'"),
    ("folding metal chairs", 18, "Rustjaw eyes his Geiger needle nervously. 'Warm chairs — intensity 5 glow! I'll store 'em behind the lead wall for Radioactivist buyers!'"),
    ("radioactive wastes", 22, "Rustjaw waves tongs at the rusty drum. 'Intensity 6 hot sludge! Only Radioactivist pilgrims buy these — let's move it quick!'"),
    ("mnemoxing", 20, "Rustjaw admires his reflection in the paired plates. 'Polished like mirror-steel even broken!'"),
    ("pocket elevator", 24, "Rustjaw turns the heavy dead cylinder over. 'Dead cells, yet real anti-grav micro-coils inside!'"),
    ("pollinator", 15, "Rustjaw chuckles. 'Busted pollinator, still got shiny brass mesh inside for my parts bin!'"),
    ("toaster", 24, "Rustjaw gleams! 'A chrome bread-burner of the Ancients — Archivists practically weep over polished chrome!'"),
    ("harmonica", 20, "Rustjaw blows a dusty blues chord! 'Campfire music keeps morale high out past the stockade!'"),
    ("vinyl record", 18, "Rustjaw tilts the black grooved disc in the firelight. 'An Ancient sound-platter! Glossy black ritual disc!'"),
)

_NON_CURIOSITY_NAMES: frozenset[str] = frozenset(
    {
        "medi-kit",
        "field antidote",
        "anti-radiation serum",
        "cur-in dose",
        "trail rations",
        "stim dose",
        "accelera dose",
        "pain reducer",
        "mind booster",
        "energy cloak",
        "atomic energy cell",
        "chemical energy cell",
        "hydrogen energy cell",
        "solar energy cell",
        "ammo clip",
    }
)


def appraise_curiosity_item(item_name: str, notes: str = "") -> dict[str, Any] | None:
    """Return Old Rustjaw's appraisal dict if an inventory item is a sellable 1978 salvage curiosity."""
    name = str(item_name or "").strip()
    low = name.lower()
    if not name or low.startswith("unidentified ") or low in _NON_CURIOSITY_NAMES:
        return None
    low_notes = str(notes or "").lower()
    is_salvage_note = any(
        tok in low_notes for tok in ("salvage", "scavenge", "curiosity", "d100=", "ruin cache")
    )
    interactive_kind = _detect_interactive_curiosity(low)
    for keyword, base_price, quip in _CURIOSITY_APPRAISALS:
        if keyword in low:
            return {
                "name": name,
                "offer_domars": base_price,
                "appraisal_quote": quip,
                "usable_curiosity": interactive_kind is not None,
                "curiosity_action_label": _INTERACTIVE_CURIOSITY_LABELS.get(interactive_kind or ""),
            }
    if is_salvage_note:
        return {
            "name": name,
            "offer_domars": 20,
            "appraisal_quote": (
                f"Old Rustjaw turns '{name}' over with a brass loupe. "
                "'Genuine pre-Collapse oddity! Some village shaman will treasure this.'"
            ),
            "usable_curiosity": interactive_kind is not None,
            "curiosity_action_label": _INTERACTIVE_CURIOSITY_LABELS.get(interactive_kind or ""),
        }
    return None


_INTERACTIVE_CURIOSITY_LABELS: dict[str, str] = {
    "martian_snovi": "Taste Martian Snovi (1978 Gamble: Permanent +2 CN/+2d6 HP vs Cramps!)",
    "rad_detector": "Clip Pocket Radiation Detector to Belt (Permanent Fallout Warning)",
    "pleasure_globe": "Activate Pleasure Globe (Soothing +1d4 HP Morale Boost)",
    "film_can": "Host Haven Lantern Screening (+25 XP Hearth Tale)",
}


def _detect_interactive_curiosity(lower_name: str) -> str | None:
    if "martian snovi" in lower_name or "regeneration grass" in lower_name:
        return "martian_snovi"
    if "radiation intensity indicator" in lower_name:
        return "rad_detector"
    if "pleasure globe" in lower_name:
        return "pleasure_globe"
    if "film can" in lower_name or "mickey mouse" in lower_name:
        return "film_can"
    return None


def resolve_curiosity_interaction(
    character: CharacterSheet,
    inventory_index: int,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Execute fun interactive 1978 Gamma World effects on iconic salvage curiosities at Haven."""
    if inventory_index < 0 or inventory_index >= len(character.inventory):
        raise ValueError("Invalid inventory slot for curiosity interaction.")
    slot = character.inventory[inventory_index]
    if slot.quantity <= 0:
        raise ValueError("That inventory slot is empty.")

    kind = _detect_interactive_curiosity(slot.name.strip().lower())
    if kind is None:
        raise ValueError(
            f"'{slot.name}' has no special activation effect — sell it to Old Rustjaw for Domars!"
        )

    gen = rng if rng is not None else random.Random()
    explorer = character.name or "Explorer"
    working = character.model_copy(deep=True)
    haven_state = copy.deepcopy(working.haven_state) if isinstance(working.haven_state, dict) else {}
    explorer_flags = extract_permanent_explorer_flags(working)
    inv = [entry.model_copy() for entry in working.inventory]

    def _consume_one() -> None:
        if inv[inventory_index].quantity > 1:
            inv[inventory_index] = inv[inventory_index].model_copy(
                update={"quantity": inv[inventory_index].quantity - 1}
            )
        else:
            inv.pop(inventory_index)

    xp_awarded = 0
    if kind == "martian_snovi":
        if bool(explorer_flags.get("snovi_consumed")):
            raise ValueError(
                "1978 Rule: Only one dose of Martian Snovi may ever be consumed per explorer! Sell extra cans to Old Rustjaw."
            )
        _consume_one()
        explorer_flags["snovi_consumed"] = True
        haven_state["snovi_consumed"] = True
        if gen.random() < 0.50:
            hp_gain = roll_dice(2, 6, rng=gen)
            old_cn = int(working.attributes.constitution)
            new_cn = min(18, old_cn + 2)
            new_attrs = working.attributes.model_copy(update={"constitution": new_cn})
            new_max = working.max_hp + hp_gain
            new_cur = working.current_hp + hp_gain
            working = working.model_copy(
                deep=True,
                update={
                    "attributes": new_attrs,
                    "max_hp": new_max,
                    "current_hp": new_cur,
                    "inventory": inv,
                    "haven_state": haven_state,
                    "explorer_flags": explorer_flags,
                },
            )
            dialogue = (
                f"Braving the horrific swamp-rot smell, {explorer} swallows the #303 Martian Snovi — "
                f"and surges with glowing regeneration! Permanently gained CN {old_cn} -> {new_cn} and +{hp_gain} Max HP!"
            )
            summary = f"Consumed Martian Snovi: permanent +{new_cn - old_cn} CN & +{hp_gain} Max HP ({new_cur}/{new_max} HP)!"
        else:
            cramp_dmg = roll_dice(1, 6, rng=gen)
            new_cur = max(1, working.current_hp - cramp_dmg)
            working = working.model_copy(
                deep=True,
                update={
                    "current_hp": new_cur,
                    "inventory": inv,
                    "haven_state": haven_state,
                    "explorer_flags": explorer_flags,
                },
            )
            dialogue = (
                f"Gagging at the foul taste of ancient regeneration grass, {explorer} doubles over with violent "
                f"wasteland stomach cramps ({cramp_dmg} HP)! Doc Vex shakes their head and pours strong mint tea."
            )
            summary = f"Consumed Martian Snovi: violent stomach cramps dealt {cramp_dmg} HP ({new_cur}/{working.max_hp} HP)."
    elif kind == "rad_detector":
        if bool(explorer_flags.get("has_rad_detector")):
            raise ValueError("Explorer already carries an active Pocket Radiation Detector on their belt!")
        _consume_one()
        explorer_flags["has_rad_detector"] = True
        haven_state["has_rad_detector"] = True
        working = working.model_copy(
            deep=True,
            update={
                "inventory": inv,
                "haven_state": haven_state,
                "explorer_flags": explorer_flags,
            },
        )
        dialogue = (
            f"{explorer} clips the pristine Pocket Radiation Intensity Indicator to their utility belt — "
            "its amber needle ticks reassuringly, reducing wasteland radiation hazard intensity by 1 in future Deathlands!"
        )
        summary = "Equipped Pocket Radiation Detector (-1 incoming wilderness radiation intensity, min 3)."
    elif kind == "pleasure_globe":
        heal_amt = roll_dice(1, 4, rng=gen)
        old_hp = working.current_hp
        new_hp = min(working.max_hp, old_hp + heal_amt)
        healed = max(0, new_hp - old_hp)
        working = working.model_copy(deep=True, update={"current_hp": new_hp})
        dialogue = (
            f"Grasping the smooth pre-Collapse Pleasure Globe firmly beside the Haven hearth, {explorer} "
            f"feels deep serene warmth wash away trail aches (+{healed} HP)."
        )
        summary = f"Used Pleasure Globe: restored {healed} HP ({new_hp}/{working.max_hp} HP)."
    else:
        _consume_one()
        xp_res, working = award_experience(
            working.model_copy(deep=True, update={"inventory": inv}),
            25,
            reason="Hosted Haven hearth screening of pre-Collapse film reel",
        )
        xp_awarded = int(xp_res["xp_awarded"])
        dialogue = (
            f"Old Rustjaw rigs a lantern behind the salvaged film can! Half of Haven Outpost cheers in wonder "
            f"as the ancient 'Mickey Mouse' silhouette dances across the stockade wall (+{xp_awarded} XP)!"
        )
        summary = f"Screened pre-Collapse Film Can for Haven Outpost (+{xp_awarded} XP)."

    return (
        {
            "curiosity_kind": kind,
            "item_name": slot.name,
            "dialogue": dialogue,
            "summary": summary,
            "xp_awarded": xp_awarded,
        },
        working,
    )


# ---------------------------------------------------------------------------
# 10. Dynamic Sector Contracts & Explorer Titles
# ---------------------------------------------------------------------------

def build_initial_sector_contracts(
    expedition: dict[str, Any],
    seed: int,
) -> list[dict[str, Any]]:
    """Build 3 replayable wasteland contracts tailored to the generated 37-hex sector."""
    gen = random.Random(int(seed) ^ 0x2F8B41C3)
    sector = str(expedition.get("sector_name") or "this sector")
    has_rad = any(h.get("poi") == "rad_hotspot" for h in expedition.get("hexes", []))
    has_alliance = any(h.get("poi") == "alliance_outpost" for h in expedition.get("hexes", []))

    contracts: list[dict[str, Any]] = [
        {
            "id": "contract-vault",
            "title": "Breach the Sector Vault Spire",
            "patron": "Caravan Master Tilda",
            "description": f"Locate and breach the sealed Ancient Vault on the outer ring of {sector}.",
            "goal_type": "vault_breached",
            "target": 1,
            "progress": 0,
            "reward_domars": 120,
            "reward_xp": 200,
            "accepted": True,
            "completed": False,
            "claimed": False,
        },
        {
            "id": "contract-survey",
            "title": "Frontier Cartographer Survey",
            "patron": "Shaman Orla",
            "description": f"Scout and explore at least 8 distinct hexes across {sector} for the Haven atlas.",
            "goal_type": "hexes_visited",
            "target": 8,
            "progress": 1,
            "reward_domars": 65,
            "reward_xp": 120,
            "accepted": False,
            "completed": False,
            "claimed": False,
        },
    ]

    if has_alliance and gen.random() < 0.7:
        contracts.append(
            {
                "id": "contract-diplomat",
                "title": "Cryptic Alliance Envoy Contact",
                "patron": "Brotherhood Liaison",
                "description": "Make contact with a Cryptic Alliance outpost or patrol in this sector.",
                "goal_type": "alliances_met",
                "target": 1,
                "progress": 0,
                "reward_domars": 80,
                "reward_xp": 150,
                "accepted": False,
                "completed": False,
                "claimed": False,
            }
        )
    elif has_rad:
        contracts.append(
            {
                "id": "contract-rad-survey",
                "title": "Hot-Zone Dosimetry Run",
                "patron": "Doc Vex",
                "description": "Enter and survive a glowing Radioactive Hotspot hex to log isotope readings.",
                "goal_type": "rad_visited",
                "target": 1,
                "progress": 0,
                "reward_domars": 90,
                "reward_xp": 160,
                "accepted": False,
                "completed": False,
                "claimed": False,
            }
        )
    else:
        contracts.append(
            {
                "id": "contract-scavenge",
                "title": "Salvage Run for Haven",
                "patron": "Old Rustjaw",
                "description": "Scavenge 3 wasteland hexes or ruin caches across the sector.",
                "goal_type": "hexes_scavenged",
                "target": 3,
                "progress": 0,
                "reward_domars": 75,
                "reward_xp": 130,
                "accepted": False,
                "completed": False,
                "claimed": False,
            }
        )
    return contracts


def sync_sector_contract_progress(expedition: dict[str, Any]) -> list[dict[str, Any]]:
    """Recompute live completion status on all active sector contracts from map telemetry."""
    contracts = expedition.get("contracts")
    if not isinstance(contracts, list):
        return []
    hexes = expedition.get("hexes") or []
    visited_count = sum(1 for h in hexes if h.get("visited"))
    scavenged_count = sum(1 for h in hexes if h.get("scavenged"))
    rad_visited = sum(
        1 for h in hexes if h.get("visited") and (h.get("poi") == "rad_hotspot" or h.get("terrain") == "radioactive_zones")
    )
    alliances_met = int(expedition.get("alliances_met", 0))
    vault_done = 1 if expedition.get("objective_completed") else 0

    for c in contracts:
        if not isinstance(c, dict):
            continue
        gtype = c.get("goal_type")
        if gtype == "vault_breached":
            c["progress"] = vault_done
        elif gtype == "hexes_visited":
            c["progress"] = visited_count
        elif gtype == "hexes_scavenged":
            c["progress"] = scavenged_count
        elif gtype == "rad_visited":
            c["progress"] = rad_visited
        elif gtype == "alliances_met":
            c["progress"] = alliances_met
        target = max(1, int(c.get("target", 1)))
        if int(c.get("progress", 0)) >= target:
            c["completed"] = True
    return contracts


def refresh_explorer_titles(character: CharacterSheet) -> CharacterSheet:
    """Award earned wasteland titles/epithets onto a character sheet based on deeds & stats."""
    titles = list(character.explorer_titles or [])

    def _grant(title: str) -> None:
        if title not in titles:
            titles.append(title)

    journal = character.campaign_journal or []
    exp_state = character.expedition_state if isinstance(character.expedition_state, dict) else None
    if (exp_state and exp_state.get("objective_completed")) or any(
        str(e.get("event_type")) == "vault_objective"
        and any(tok in str(e.get("title", "")).lower() for tok in ("breached", "mastered"))
        for e in journal
    ):
        _grant("Vault Breacher")
    if len(get_unlocked_lore_ids(character)) >= 6:
        _grant("Keeper of Ancient Slates")
    if any(score >= 25 for score in get_campaign_faction_reputation(character).values()):
        _grant("Envoy of the Wastes")
    if character.xp >= 3000:
        _grant("Seasoned Wastelander")
    if get_active_companion_robot(character) is not None:
        _grant("Iron-Escorted Scout")
    if any(str(e.get("event_type")) == "radiation" for e in journal):
        _grant("Radiation-Tempered")
    if character.domars >= 500:
        _grant("Domar Baron")

    if titles == list(character.explorer_titles or []):
        return character
    return character.model_copy(deep=True, update={"explorer_titles": titles})


# ---------------------------------------------------------------------------
# 11. Map Decoration & Salvage Pouch Parser
# ---------------------------------------------------------------------------

_DOMAR_POUCH_RE = re.compile(
    r"leather\s+pouch.*?(\d+)\s*[-–]\s*(\d+)\s*domars|\((\d+)d(\d+)\)",
    re.IGNORECASE,
)


def parse_salvage_domar_pouch(
    description: str,
    rng: random.Random | None = None,
) -> int | None:
    """If a 1978 salvage description is a domar/coin stash (e.g. '10d6' or '5d10 x 10'), roll it cleanly."""
    text = str(description or "")
    if "domar" not in text.lower():
        return None
    gen = rng if rng is not None else random.Random()
    dice_mult_match = re.search(
        r"\((\d+)d(\d+)(?:\s*[x×*]\s*(\d+))?\)",
        text,
        re.IGNORECASE,
    )
    if dice_mult_match:
        count = max(1, min(30, int(dice_mult_match.group(1))))
        sides = max(2, min(100, int(dice_mult_match.group(2))))
        mult = max(1, min(100, int(dice_mult_match.group(3)))) if dice_mult_match.group(3) else 1
        return roll_dice(count, sides, rng=gen) * mult
    range_match = re.search(r"(\d+)\s*[-–]\s*(\d+)\s*domars", text, re.IGNORECASE)
    if range_match:
        lo, hi = int(range_match.group(1)), int(range_match.group(2))
        return gen.randint(min(lo, hi), max(lo, hi))
    return None


def _build_duralloy_highway(hexes: list[dict[str, Any]]) -> list[list[int]]:
    """Trace a scenic duralloy highway path from (0, 0) out toward the Vault or farthest ruin."""
    by_coord = {(int(h["q"]), int(h["r"])): h for h in hexes}
    target = None
    for h in hexes:
        if h.get("poi") == "vault_objective":
            target = (int(h["q"]), int(h["r"]))
            break
    if target is None:
        return [[0, 0]]

    path: list[list[int]] = [[0, 0]]
    cur_q, cur_r = 0, 0
    for _ in range(6):
        if (cur_q, cur_r) == target:
            break
        best_next = None
        best_dist = 999
        for dq, dr in ((1, 0), (1, -1), (0, -1), (-1, 0), (-1, 1), (0, 1)):
            nq, nr = cur_q + dq, cur_r + dr
            if (nq, nr) not in by_coord:
                continue
            d = (abs(nq - target[0]) + abs(nq + nr - target[0] - target[1]) + abs(nr - target[1])) // 2
            if d < best_dist:
                best_dist = d
                best_next = (nq, nr)
        if best_next is None or [best_next[0], best_next[1]] in path:
            break
        path.append([best_next[0], best_next[1]])
        cur_q, cur_r = best_next
    return path


def enrich_expedition_map(expedition: dict[str, Any], seed: int) -> dict[str, Any]:
    """Attach named landmarks, scene art, weather, highway, and contracts using an isolated RNG.

    Because this runs with a separate RNG seeded from ``seed ^ 0x5A3C9E1B``,
    it never disturbs core 37-hex terrain/POI determinism.
    """
    enriched = copy.deepcopy(expedition)
    meta_rng = random.Random(int(seed) ^ 0x5A3C9E1B)

    used_names_by_terrain: dict[str, list[tuple[str, str]]] = {}
    for terrain, entries in TERRAIN_LANDMARKS.items():
        shuffled = list(entries)
        meta_rng.shuffle(shuffled)
        used_names_by_terrain[terrain] = shuffled

    for entry in enriched.get("hexes", []):
        terrain = str(entry.get("terrain") or "clear")
        poi = entry.get("poi")
        pool = used_names_by_terrain.get(terrain) or list(TERRAIN_LANDMARKS["clear"])
        if pool:
            lm_name, lm_hook = pool.pop(0)
        else:
            lm_name, lm_hook = meta_rng.choice(TERRAIN_LANDMARKS.get(terrain, TERRAIN_LANDMARKS["clear"]))

        if poi == "settlement":
            entry["landmark_name"] = str(entry.get("poi_label") or "Haven Outpost")
            entry["landmark_hook"] = "Fortified timber & scrap palisades humming with frontier trade, rumors, and cookfire warmth."
        elif poi == "vault_objective":
            entry["landmark_name"] = str(entry.get("poi_label") or "Ancient Vault Spire")
            entry["landmark_hook"] = "Monumental pre-Cataclysm titanium blast doors gleaming beneath mossy cliffs."
        elif poi == "medical_bunker":
            entry["landmark_name"] = str(entry.get("poi_label") or "Ancient Medical Bunker")
            entry["landmark_hook"] = "Intact subterranean clinic humming with emergency Rejuv-Chamber power."
        else:
            entry["landmark_name"] = lm_name
            entry["landmark_hook"] = lm_hook

        entry["scene_image"] = resolve_scene_image(terrain, poi=poi)
        entry.setdefault("rumored", False)

    enriched["weather"] = roll_sector_weather("clear", 1, rng=meta_rng)
    enriched["duralloy_highway"] = _build_duralloy_highway(enriched.get("hexes", []))
    enriched["visited_path"] = [[0, 0]]
    enriched["seen_vignettes"] = []
    enriched["alliances_met"] = 0
    enriched["rumors_heard"] = []
    enriched["contracts"] = build_initial_sector_contracts(enriched, seed)
    return enriched


def _fallback_expedition_id(expedition: dict[str, Any]) -> str:
    """Derive a deterministic fallback expedition_id for legacy saved expeditions."""
    raw = (
        f"{expedition.get('sector_id') or ''}|"
        f"{expedition.get('sector_name') or ''}|"
        f"{expedition.get('seed') or ''}"
    )
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:10]
    return f"exp-legacy-{digest}"


def ensure_expedition_living_fields(expedition: dict[str, Any]) -> dict[str, Any]:
    """Backfill living-world fields onto older saved expedition states seamlessly."""
    if not isinstance(expedition, dict):
        return expedition
    resolved_exp_id = (
        str(expedition.get("expedition_id") or "").strip()
        or _fallback_expedition_id(expedition)
    )
    resolved_combat_ids = list(expedition.get("resolved_combat_ids") or [])
    resolved_encounter_ids = list(expedition.get("resolved_encounter_ids") or [])
    if expedition.get("weather") and all(h.get("landmark_name") for h in expedition.get("hexes", [])):
        expedition.setdefault("visited_path", [[int(expedition.get("current_q", 0)), int(expedition.get("current_r", 0))]])
        expedition.setdefault("contracts", build_initial_sector_contracts(expedition, int(expedition.get("seed", 1))))
        expedition.setdefault("seen_vignettes", [])
        expedition.setdefault("alliances_met", 0)
        expedition.setdefault("rumors_heard", [])
        expedition.setdefault("duralloy_highway", _build_duralloy_highway(expedition.get("hexes", [])))
        expedition["expedition_id"] = resolved_exp_id
        expedition["resolved_combat_ids"] = resolved_combat_ids
        expedition["resolved_encounter_ids"] = resolved_encounter_ids
        return expedition

    seed = int(expedition.get("seed") or 1978)
    backfilled = enrich_expedition_map(expedition, seed)
    # Preserve existing current position & progress
    backfilled["visited_path"] = expedition.get("visited_path") or [
        [0, 0],
        [int(expedition.get("current_q", 0)), int(expedition.get("current_r", 0))],
    ]
    if expedition.get("contracts"):
        backfilled["contracts"] = expedition["contracts"]
    backfilled["seen_vignettes"] = list(expedition.get("seen_vignettes") or [])
    backfilled["alliances_met"] = int(expedition.get("alliances_met") or 0)
    backfilled["rumors_heard"] = list(expedition.get("rumors_heard") or [])
    backfilled["expedition_id"] = resolved_exp_id
    backfilled["resolved_combat_ids"] = resolved_combat_ids
    backfilled["resolved_encounter_ids"] = resolved_encounter_ids
    return backfilled


def build_world_codex_payload(
    data: GameData,
    character: CharacterSheet | None = None,
) -> dict[str, Any]:
    """Assemble the full World & Lore Codex payload for ``GET /api/world/codex``."""
    unlocked_ids = set(get_unlocked_lore_ids(character))
    slates: list[dict[str, Any]] = []
    for entry in LORE_CODEX:
        is_unlocked = entry["id"] in unlocked_ids
        slates.append(
            {
                "id": entry["id"],
                "code": entry["code"],
                "title": entry["title"],
                "era": entry["era"],
                "category": entry["category"],
                "unlocked": is_unlocked,
                "starter": bool(entry.get("starter", False)),
                "hint": entry["hint"],
                "excerpt": entry["excerpt"] if is_unlocked else None,
            }
        )

    raw_alliances = (data.alliances or {}).get("alliances", []) if isinstance(data.alliances, dict) else []
    alliances: list[dict[str, Any]] = []
    for alliance in raw_alliances:
        standing = evaluate_alliance_standing(alliance, character)
        alliances.append(
            {
                "id": alliance["id"],
                "name": alliance["name"],
                "aliases": alliance.get("aliases", []),
                "summary": alliance.get("summary", ""),
                "goals": alliance.get("goals", ""),
                "membership": alliance.get("membership", ""),
                "headquarters_or_locations": alliance.get("headquarters_or_locations", ""),
                "secret_sign": alliance.get("secret_sign", "None specified."),
                "attitude": alliance.get("attitude", ""),
                "emblem": standing["emblem"],
                "emblem_url": standing["emblem_url"],
                "in_campaign": standing["in_campaign"],
                "reputation": standing["reputation"],
                "standing": standing["standing"],
                "reaction_mod": standing["reaction_mod"],
                "explorer_verdict": standing["reasons"],
            }
        )

    campaign_active = has_active_campaign(character)
    active_campaign = get_active_campaign(character) if campaign_active else None
    spine_status = get_campaign_spine_status(character)
    frontier_memory = get_frontier_memory_view(character)
    faction_clocks = get_faction_clocks_view(character)
    haven_prosperity = (
        copy.deepcopy(active_campaign["haven_prosperity"])
        if active_campaign is not None
        else compute_haven_prosperity({})
    )
    sector_memory_map = frontier_memory["sectors"]
    recovered_sector_ids = {
        str(f.get("sector_id") or "").strip().lower()
        for f in ((spine_status or {}).get("signal_fragments") or [])
        if isinstance(f, dict) and f.get("sector_id")
    }
    finale_active = bool(
        campaign_active
        and spine_status
        and spine_status.get("omega_clearance")
        and not spine_status.get("finale_completed")
    )
    nemeses_view = get_campaign_nemeses_view(character) if campaign_active else []
    active_nemesis_by_sector: dict[str, dict[str, Any]] = {}
    for nem in nemeses_view:
        if nem.get("status") != "defeated":
            active_nemesis_by_sector.setdefault(str(nem.get("current_sector_id") or ""), nem)

    enriched_sectors: list[dict[str, Any]] = []
    for sec in SECTOR_ATLAS:
        sec_copy = copy.deepcopy(sec)
        sec_copy["memory"] = copy.deepcopy(sector_memory_map.get(sec["id"])) if campaign_active else None
        sec_copy["signal_fragment_recovered"] = bool(sec["id"] in recovered_sector_ids)
        sec_copy["is_finale_sector"] = bool(finale_active and sec["id"] == "starport-omega-deadzone")
        sec_copy["nemesis"] = (
            copy.deepcopy(active_nemesis_by_sector[sec["id"]])
            if sec["id"] in active_nemesis_by_sector
            else None
        )
        enriched_sectors.append(sec_copy)

    return {
        "hero_image": WORLD_ATLAS_HERO_IMAGE,
        "year": 2471,
        "has_active_campaign": campaign_active,
        "campaign": get_campaign_summary(character),
        "spine_status": spine_status,
        "haven_prosperity": haven_prosperity,
        "faction_clocks": faction_clocks,
        "nemeses": nemeses_view,
        "frontier_memory": frontier_memory,
        "world_events": list(frontier_memory["world_events"]),
        "eras": list(WORLD_ERAS),
        "sectors": enriched_sectors,
        "weather_conditions": list(WEATHER_CONDITIONS),
        "alliances": alliances,
        "lore_slates": slates,
        "unlocked_count": len(unlocked_ids),
        "total_lore_count": len(LORE_CODEX),
        "haven_npcs": [
            {
                "id": npc["id"],
                "short_id": npc["short_id"],
                "name": npc["name"],
                "role": npc["role"],
                "glyph": npc["glyph"],
                "portrait_url": npc["portrait_url"],
                "rumor_hint": npc["rumor_hint"],
            }
            for npc in HAVEN_NPCS
        ],
    }
