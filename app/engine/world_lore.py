"""1978 Gamma World (2471 AD) Living World, Lore Codex, Faction Standing, & Weird Wasteland Engine.

Pure Python rules & world-building module (no FastAPI imports). All public
functions are deterministic when given an explicit ``random.Random`` instance
and never mutate caller-owned ``CharacterSheet`` objects.
"""

from __future__ import annotations

import copy
import random
import re
from typing import Any

from app.engine.characters import CharacterSheet, CharacterType
from app.engine.data_store import GameData
from app.engine.dice import roll_dice
from app.engine.experience import award_experience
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


def resolve_scene_image(
    terrain: str | None = None,
    *,
    poi: str | None = None,
    event_type: str | None = None,
    vignette_id: str | None = None,
) -> str:
    """Resolve the atmospheric vintage 1978 scene illustration URL for a hex or event."""
    if vignette_id == "mech_land_farm":
        return SCENE_IMAGE_BY_POI["mech_land"]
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

SECTOR_ATLAS: tuple[dict[str, str], ...] = (
    {
        "name": "Sector 7: The Shattered Spire",
        "tagline": "Fallen orbital relay tower surrounded by overgrown commuter highways and restless scavengers.",
        "vibe": "Classic mixed ruins, amber prairie, and hidden subterranean vaults.",
    },
    {
        "name": "Glass Crater Basin",
        "tagline": "A fusion-scarred depression from April 17, 2322 ringed by trinitite flats and bold relic hunters.",
        "vibe": "High-stakes isotope craters, desert vitrification, and Radioactivist shrines.",
    },
    {
        "name": "Bramble Verge",
        "tagline": "Bioluminescent timberlands swallowing pre-Cataclysm suburbs and runaway Mech-Land hedgerows.",
        "vibe": "Mutant flora, dense timber shadows, and Brotherhood of Thought safe trails.",
    },
    {
        "name": "Rustbelt Deadlands",
        "tagline": "Skeletal factory yards and collapsed duralloy overpasses patrolled by erratic Ancient service drones.",
        "vibe": "Heavy salvage yards, rogue robotic protocols, and Iron Society ambush lanes.",
    },
    {
        "name": "Old Metro Floodplain",
        "tagline": "Half-drowned subway concourses and sunken barge channels humming with marsh mutagens.",
        "vibe": "Brackish causeways, sunken transit caches, and amphibious predators.",
    },
    {
        "name": "Cinder Ridge Sector",
        "tagline": "Jagged volcanic-scarred basalt passes guarding sealed Cold-War style Ancient mountain bunkers.",
        "vibe": "Highland switchbacks, buried triage clinics, and steep ambush crags.",
    },
    {
        "name": "Mech-Land Fringe 44",
        "tagline": "Perimeter of a still-active automated robot farm where glowing crops grow behind humming duralloy fences.",
        "vibe": "Surreal retro-tech agriculture, Followers of the Voice pilgrims, and preserved rations.",
    },
    {
        "name": "Starport Omega Deadzone",
        "tagline": "Cratered shuttle aprons and half-melted launch gantries rumored to hide starship salvage.",
        "vibe": "Extreme Ancient relics, scorched shuttle pods, and fierce Archivist expeditions.",
    },
)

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

WEATHER_CONDITIONS: tuple[dict[str, str], ...] = (
    {
        "id": "clear_sky",
        "label": "Clear Fallout Sky",
        "glyph": "☀",
        "atmosphere": "Pale amber sunlight cuts cleanly across the ruins; visibility stretches to the distant ridges.",
        "hint": "Ideal scouting visibility across open terrain.",
    },
    {
        "id": "dust_squall",
        "label": "Amber Dust Squall",
        "glyph": "≈",
        "atmosphere": "Hot gusts whip fine ochre grit across weathered steel, softening footsteps and silhouettes.",
        "hint": "Evasion rolls feel easier under blowing dust.",
    },
    {
        "id": "spore_drift",
        "label": "Mutant Spore Drift",
        "glyph": "✦",
        "atmosphere": "Luminous golden pollen and weird drifting spores float lazily through the heavy air.",
        "hint": "Mutant flora and beasts stir restlessly across the sector.",
    },
    {
        "id": "acid_drizzle",
        "label": "Stinging Acid Drizzle",
        "glyph": "☂",
        "atmosphere": "A thin coppery rain hisses softly against alloy armor and leaves pitted droplets on stone.",
        "hint": "Shelter at Haven Outpost or camp cover keeps spirits steady.",
    },
    {
        "id": "ion_static",
        "label": "Ion Static Storm",
        "glyph": "⚡",
        "atmosphere": "High-altitude static crackles in bruised green clouds, making Ancient tech hum faintly.",
        "hint": "Ancient terminals and robots pulse with strange diagnostic chatter.",
    },
    {
        "id": "phosphor_fog",
        "label": "Phosphorescent Fog",
        "glyph": "☁",
        "atmosphere": "Eerie pale-emerald mist curls around shattered girders, lending every shadow an uncanny glow.",
        "hint": "Keep alert — ambushes and weird encounters hide in the mist.",
    },
)


def roll_sector_weather(
    terrain: str = "clear",
    watch: int = 1,
    rng: random.Random | None = None,
) -> dict[str, str]:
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
            return dict(entry)
    return dict(WEATHER_CONDITIONS[0])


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
    rep = int((character.faction_reputation or {}).get(alliance_id, 0)) if character else 0

    mod = 0
    reasons: list[str] = []

    if character is not None:
        ctype = character.character_type
        powered = _has_powered_tech(character)
        robot = get_active_companion_robot(character)
        rad_affinity = _has_radiation_affinity(character)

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
        "reputation": rep,
        "standing": standing_label_for_score(rep),
        "reaction_mod": mod,
        "reasons": reasons or ["No strong faction bias yet."],
        "lore_id": profile.get("lore_id"),
    }


def adjust_faction_reputation(
    character: CharacterSheet,
    alliance_id: str,
    delta: int,
) -> tuple[int, str, CharacterSheet]:
    """Adjust persisted Cryptic Alliance standing clamped to [-100, +100]."""
    key = str(alliance_id or "").strip().lower()
    if not key:
        return 0, "Neutral", character.model_copy(deep=True)
    rep_map = dict(character.faction_reputation or {})
    new_score = max(-100, min(100, int(rep_map.get(key, 0)) + int(delta)))
    rep_map[key] = new_score
    updated = character.model_copy(deep=True, update={"faction_reputation": rep_map})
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
        "scene_image": "/assets/images/scenes/terrain-ruins.webp",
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
        "scene_image": "/assets/images/scenes/terrain-desert.webp",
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
        "scene_image": "/assets/images/scenes/terrain-mountains.webp",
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
        "scene_image": "/assets/images/scenes/terrain-radioactive_zones.webp",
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
        "scene_image": "/assets/images/scenes/terrain-ruins.webp",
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
        "scene_image": "/assets/images/scenes/terrain-water_areas.webp",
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
        "name": "Shaman Orla",
        "role": "Village Elder & Keeper of Old Tales",
        "glyph": "✦",
        "greetings": (
            "The embers whispered you'd return with dust on your cloak, {explorer}. Sit — the Black Years grow shorter whenever bold scouts map the Death Lands.",
            "Good iron and steady eyes, {explorer}. Tell me what weird relic hums in your pack today, and I'll share an old story from before the fire.",
            "Mind the glow-craters after dusk, {explorer}. Even tough {ctype} blood remembers the seven-day fever.",
        ),
        "rumor_hint": "Shares free oral lore and whispers where untouched ruins sleep.",
    },
    {
        "id": "old-rustjaw",
        "name": "Old Rustjaw",
        "role": "Curiosity Appraiser & Scrap Baron",
        "glyph": "⚙",
        "greetings": (
            "Ha! Don't tell me you threw away a perfectly good pre-Collapse toaster, {explorer}! Bring me your weirdest ruin curiosities — I pay honest domars!",
            "Got brass nameplates? Musical tubes? Shiny Ancient boxes nobody understands? Lay 'em on my crate, {explorer}!",
            "The Archivists go wild for shiny old-world kitchenware, {explorer}. Help me stock my stall and we both eat well!",
        ),
        "rumor_hint": "Appraises and buys weird 1978 salvage curiosities for crisp Domars.",
    },
    {
        "id": "master-tilda",
        "name": "Caravan Master Tilda",
        "role": "Rumor Broker & Bounty Quartermaster",
        "glyph": "⚑",
        "greetings": (
            "My riders just limped in off the duralloy overpass, {explorer}. For 15 domars I'll pin a live Vault, Bunker, or Alliance coordinate right onto your chart.",
            "Want steady coin on top of salvage, {explorer}? Check my Sector Contract board before you march past the stockade.",
            "Cryptic Alliances have been flashing lanterns out past the second ring. Keep your eyes peeled and your trade smile sharp.",
        ),
        "rumor_hint": "Sells live map rumors (revealing hidden hexes!) and pays Sector Contracts.",
    },
    {
        "id": "doc-vex",
        "name": "Doc Vex & Cog",
        "role": "Field Apothecary & Robot Tinker",
        "glyph": "✚",
        "greetings": (
            "Still breathing and mostly the right color! Need Field Antidotes, Anti-Radiation Serum, or fresh weld-plates for a companion chassis, {explorer}?",
            "Listen to Doc Vex: a two-round poison window is no joke out in the brambles. Never step past the gate without an Antidote or Medi-Kit!",
            "My wrench-arm Cog can patch a dented Security Escort faster than a Rejuv-Chamber blinks. Just bring domars!",
        ),
        "rumor_hint": "Stocks essential wasteland meds and field-repairs Companion Robots.",
    },
)

HAVEN_SUPPLIES: tuple[dict[str, Any], ...] = (
    {
        "id": "field-antidote",
        "name": "Field Antidote",
        "cost_domars": 18,
        "notes": "Wasteland field antidote kit purchased at Haven Outpost.",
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
)

_CURIOSITY_APPRAISALS: tuple[tuple[str, int, str], ...] = (
    ("microwave", 26, "Old Rustjaw whistles! 'An Ancient warming-box! The village chief's gonna store ceremonial jerky in this!'"),
    ("saxophone", 32, "Rustjaw blows a booming brass honk that startles three chickens! 'A war-horn of the Ancients! Worth every domar!'"),
    ("vending", 34, "Rustjaw taps the faded glass. 'An altar of bottled nectar! The Archivists will pay double for this shell!'"),
    ("diamond", 55, "Rustjaw's goggles fog up. 'Real pre-Collapse sparkle-stone! Cleanest cut I've seen in ten winters!'"),
    ("brass nameplate", 24, "'Chairman of the Board!' Rustjaw salutes. 'A sacred chieftain's badge — I know a tribal elder who'll wear this on his helmet!'"),
    ("pencil sharpener", 18, "Rustjaw cranks the tiny steel gears in awe. 'A precision dart-whittler of the Ancients!'"),
    ("soap", 16, "Rustjaw sniffs deeply. 'Smells like ancient lilac rain! Luxury barter for river-city traders!'"),
    ("battery", 22, "Rustjaw checks the terminals. 'Even drained, clean lead and alloy plates are worth good coin to Tinkers!'"),
    ("inanimator", 42, "Rustjaw blinks twice. 'A 3-dimensional-animate-inanimator?! Nobody knows what it does, which makes it priceless!'"),
    ("vetkon", 38, "Rustjaw handles the glowing tubes gingerly. 'Still holds charges! Restorationist scholars crave weird lab glass!'"),
    ("duralloy", 28, "Rustjaw raps his knuckles on the tube. 'Pure duralloy! Won't dent if a Brutorz sits on it!'"),
    ("detractor", 24, "Rustjaw squints at the leaky casing. 'Retractable detractors — classic pre-Collapse mystery hardware!'"),
    ("pollinator", 15, "Rustjaw chuckles. 'Busted pollinator, still got shiny brass mesh inside for my parts bin!'"),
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
    for keyword, base_price, quip in _CURIOSITY_APPRAISALS:
        if keyword in low:
            return {
                "name": name,
                "offer_domars": base_price,
                "appraisal_quote": quip,
            }
    if is_salvage_note:
        return {
            "name": name,
            "offer_domars": 20,
            "appraisal_quote": (
                f"Old Rustjaw turns '{name}' over with a brass loupe. "
                "'Genuine pre-Collapse oddity! Some village shaman will treasure this.'"
            ),
        }
    return None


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
    if any(score >= 25 for score in (character.faction_reputation or {}).values()):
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
    """If a 1978 salvage description is a domar pouch (e.g. '10-60 domars (10d6)'), roll it cleanly."""
    text = str(description or "")
    if "domar" not in text.lower():
        return None
    gen = rng if rng is not None else random.Random()
    dice_match = re.search(r"\((\d+)d(\d+)\)", text, re.IGNORECASE)
    if dice_match:
        count = max(1, min(30, int(dice_match.group(1))))
        sides = max(2, min(100, int(dice_match.group(2))))
        return roll_dice(count, sides, rng=gen)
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


def ensure_expedition_living_fields(expedition: dict[str, Any]) -> dict[str, Any]:
    """Backfill living-world fields onto older saved expedition states seamlessly."""
    if not isinstance(expedition, dict):
        return expedition
    if expedition.get("weather") and all(h.get("landmark_name") for h in expedition.get("hexes", [])):
        expedition.setdefault("visited_path", [[int(expedition.get("current_q", 0)), int(expedition.get("current_r", 0))]])
        expedition.setdefault("contracts", build_initial_sector_contracts(expedition, int(expedition.get("seed", 1))))
        expedition.setdefault("seen_vignettes", [])
        expedition.setdefault("alliances_met", 0)
        expedition.setdefault("rumors_heard", [])
        expedition.setdefault("duralloy_highway", _build_duralloy_highway(expedition.get("hexes", [])))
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
                "reputation": standing["reputation"],
                "standing": standing["standing"],
                "reaction_mod": standing["reaction_mod"],
                "explorer_verdict": standing["reasons"],
            }
        )

    return {
        "hero_image": WORLD_ATLAS_HERO_IMAGE,
        "year": 2471,
        "eras": list(WORLD_ERAS),
        "sectors": list(SECTOR_ATLAS),
        "weather_conditions": list(WEATHER_CONDITIONS),
        "alliances": alliances,
        "lore_slates": slates,
        "unlocked_count": len(unlocked_ids),
        "total_lore_count": len(LORE_CODEX),
        "haven_npcs": [
            {
                "id": npc["id"],
                "name": npc["name"],
                "role": npc["role"],
                "glyph": npc["glyph"],
                "rumor_hint": npc["rumor_hint"],
            }
            for npc in HAVEN_NPCS
        ],
    }
