"""Prebuilt 1978 Gamma World (2471 AD) expedition & survival narration library.

Pure Python, deterministic/seeded via injectable ``random.Random``.
Provides pulp science-fantasy wasteland prose for hex-crawl exploration across
all 7 canonical 1st Edition terrains, watch cycles, points of interest,
scavenging, Cryptic Alliance encounters, parley/evasion/stage overrides,
wasteland camping, radiation & poison matrices, antidotes, mutation
manifestations, Ancient high-tech medical devices, and Vault objectives.
"""

from __future__ import annotations

import random

TERRAIN_TYPES: tuple[str, ...] = (
    "clear",
    "mountains",
    "forest",
    "desert",
    "water_areas",
    "ruins",
    "radioactive_zones",
)

WATCH_LABELS: tuple[str, ...] = (
    "Dawn",
    "Morning",
    "Midday",
    "Afternoon",
    "Dusk",
    "Night",
)

POI_KINDS: tuple[str, ...] = (
    "settlement",
    "ruin_cache",
    "alliance_outpost",
    "rad_hotspot",
    "medical_bunker",
    "vault_objective",
)

SCAVENGE_OUTCOMES: tuple[str, ...] = (
    "relic",
    "domars",
    "supplies",
    "nothing",
    "ambush",
    "hazard",
)

ALLIANCE_ATTITUDE_BANDS: tuple[str, ...] = (
    "friendly",
    "cautious",
    "hostile",
)

PARLEY_ACTIONS: tuple[str, ...] = (
    "parley",
    "evade",
    "stage_override",
)

RADIATION_OUTCOMES: tuple[str, ...] = (
    "no_effect",
    "damage",
    "mutation",
    "defect",
    "death",
    "immune",
)

POISON_OUTCOMES: tuple[str, ...] = (
    "no_effect",
    "damage",
    "death_window",
    "death",
    "immune",
)

ADVANCED_MEDICAL_MODES: tuple[str, ...] = (
    "rejuv_chamber",
    "stasis_chamber",
    "life_ray",
)

_TERRAIN_DESCRIPTORS: dict[str, str] = {
    "clear": "the windswept plains",
    "mountains": "the jagged mountain crags",
    "forest": "the mutated timberland",
    "desert": "the scorched alkali waste",
    "water_areas": "the brackish marshlands",
    "ruins": "the shattered Ancient ruins",
    "radioactive_zones": "the glowing Deathland crater",
}


def _rng(rng: random.Random | None) -> random.Random:
    return rng if rng is not None else random.Random()


def _pick(templates: tuple[str, ...], rng: random.Random) -> str:
    return rng.choice(templates)


def _sentence_case(text: str) -> str:
    if not text:
        return text
    return text[0].upper() + text[1:]


def _normalize_key(value: str | None, valid: tuple[str, ...], default: str) -> str:
    if not value:
        return default
    cleaned = value.strip().lower().replace("-", "_").replace(" ", "_")
    return cleaned if cleaned in valid else default


def _normalize_watch(watch_label: str | None) -> str:
    if not watch_label:
        return "Morning"
    lookup = {label.lower(): label for label in WATCH_LABELS}
    return lookup.get(watch_label.strip().lower(), "Morning")


# ---------------------------------------------------------------------------
# 1. Expedition Start Templates
# ---------------------------------------------------------------------------

EXPEDITION_START_TEMPLATES: tuple[str, ...] = (
    "{explorer} checks straps, canteen, and worn sector charts before stepping off the trailhead into {sector}.",
    "Under the pale sky of 2471 AD, {explorer} shoulders pack and weapon and strikes out across {sector}.",
    "Leaving the last stockade watchtower behind, {explorer} crosses the frontier markers into uncharted {sector}.",
    "With compass needle trembling near buried Ancient steel, {explorer} begins the long trek through {sector}.",
    "Rations stowed and eyes scanning the broken horizon, {explorer} marches into the wild reaches of {sector}.",
    "The wind carries dust and distant static as {explorer} sets out to map the secrets and perils of {sector}.",
)

EXPEDITION_START_ROBOT_CAMEOS: tuple[str, ...] = (
    "{robot} glides into formation beside {explorer}, optical sensors sweeping the treeline with a faint servo hum.",
    "At {explorer}'s flank, {robot} runs a brief diagnostic chime and locks its tracking array onto the road ahead.",
    "{robot} rolls onto point behind a muted click of relays, ready to screen {explorer} against wasteland hazards.",
    "Polished alloy catching the light, {robot} calibrates its radiation counters and falls into step with {explorer}.",
    "{robot} emits an affirmative chirp from its chest speaker and takes up escort distance alongside {explorer}.",
)


def narrate_expedition_start(
    explorer_name: str,
    sector_name: str,
    robot_name: str | None = None,
    rng: random.Random | None = None,
    *,
    species: str | None = None,
    signature_mutation: str | None = None,
) -> str:
    """Return 1978 Gamma World narration for launching an expedition into a sector."""
    gen = _rng(rng)
    explorer = (explorer_name or "").strip() or "the explorer"
    sector = (sector_name or "").strip() or "the Gamma Sector"
    base = _sentence_case(
        _pick(EXPEDITION_START_TEMPLATES, gen).format(
            explorer=explorer,
            sector=sector,
        )
    )
    parts = [base]
    sp = (species or "").strip()
    mut = (signature_mutation or "").strip()
    if sp:
        parts.append(f"Keen {sp} instincts read the frontier wind ahead.")
    elif mut:
        parts.append(f"A quiet hum of {mut} steadies {explorer} past the stockade gate.")
    robot = (robot_name or "").strip()
    if robot:
        cameo = _sentence_case(
            _pick(EXPEDITION_START_ROBOT_CAMEOS, gen).format(
                explorer=explorer,
                robot=robot,
            )
        )
        parts.append(cameo)
    return " ".join(parts)


# ---------------------------------------------------------------------------
# 2. Hex Travel Templates (7 Terrains, 6 Watches, 6 POIs, Robot Cameo)
# ---------------------------------------------------------------------------

WATCH_ATMOSPHERE_TEMPLATES: dict[str, tuple[str, ...]] = {
    "Dawn": (
        "At first dawn, violet mist peels off the wasteland",
        "As a cold orange dawn breaks over the jagged horizon",
        "Under the pale rose light of early dawn",
        "While heavy dawn dew still beads on rusted alloy",
        "As the first thin shafts of dawn pierce the ash haze",
    ),
    "Morning": (
        "In the crisp morning glare",
        "Under a bright, wind-scoured morning sky",
        "As the morning sun climbs above the broken towers",
        "With morning thermals stirring dry dust across the trail",
        "Through the brisk, clear hours of morning",
    ),
    "Midday": (
        "Beneath the merciless hammer of midday heat",
        "At high midday, when shadows shrink to razor slits",
        "Under a bleached midday sun that bakes exposed stone",
        "Through the shimmering stillness of midday",
        "As midday light glares fiercely off shattered glass",
    ),
    "Afternoon": (
        "Through the long, dusty hours of afternoon",
        "As slanting afternoon sunlight stretches every ruin shadow",
        "Under amber afternoon clouds drifting across the sector",
        "While hot afternoon gusts rattle dry brush and scrap",
        "During the late afternoon push toward higher ground",
    ),
    "Dusk": (
        "At crimson dusk, as nocturnal predators stir beyond sight",
        "While purple dusk settles over the silent waste",
        "As the dying light of dusk paints the ridges in rust and gold",
        "Under gathering dusk shadows that swallow distant landmarks",
        "In the tense hush of falling dusk",
    ),
    "Night": (
        "Beneath a stark night sky laced with faint mutant constellations",
        "In the ink-black chill of wasteland night",
        "Through eerie night gloom lit only by pale moonshine and phosphorescence",
        "Under cover of night, with every snap of gravel sounding like a gunshot",
        "As the cold night wind howls across the darkened sector",
    ),
}

TERRAIN_TRAVEL_TEMPLATES: dict[str, tuple[str, ...]] = {
    "clear": (
        "{explorer} strides across rolling mutant prairie where waist-high bronze grass bends over buried highway slabs.",
        "{explorer} makes steady leagues over open scrubland dotted with sun-bleached cattle bones and tilted pylon stumps.",
        "{explorer} follows an ancient sunken roadbed across windswept plains with clear sightlines to every ridge.",
        "{explorer} pushes through open grassland where wild wildflowers bloom around half-buried plastic road signs.",
        "{explorer} covers wide prairie miles, watching distant dust plumes swirl along the empty horizon.",
        "{explorer} hikes across flat, wind-scoured turf scarred only by weathered craters from the Shadow Years.",
    ),
    "mountains": (
        "{explorer} scrambles along razor-edged shale ledges where thin mountain wind whistles through collapsed tunnel mouths.",
        "{explorer} picks a careful route across steep granite switchbacks overlooking deep, fog-choked ravines.",
        "{explorer} hauls over craggy basalt outcrops littered with shattered antennae and wind-polished stone.",
        "{explorer} navigates a narrow highland pass beneath towering cliffs streaked with rusted mineral veins.",
        "{explorer} climbs through loose scree and jagged alpine ridges where every echoed pebble warns of ambush.",
        "{explorer} threads a perilous saddle between stark mountain peaks scarred by centuries-old blast scorches.",
    ),
    "forest": (
        "{explorer} slips beneath a tangled canopy of bioluminescent pines, iron-bark oaks, and creeping crimson vines.",
        "{explorer} threads between towering mutated trunks whose warped roots split crumbling Ancient pavement.",
        "{explorer} follows game trails through dense, spore-scented woodland where unseen eyes rustle the upper boughs.",
        "{explorer} hacks past thorny brambles and luminous moss blankets that drape the forest floor in emerald shadow.",
        "{explorer} moves warily through whispering timberland alive with strange birdcalls and drifting pollen.",
        "{explorer} weaves through ancient, overgrown groves where twisted saplings erupt straight through rusted chassis hulls.",
    ),
    "desert": (
        "{explorer} trudges across blistering alkali flats where heat mirages turn distant ruins into shimmering ghosts.",
        "{explorer} crests sweeping dunes of vitrified sand that crunch faintly like powdered glass underfoot.",
        "{explorer} crosses parched badlands carved into stark red mesas and bone-dry arroyos.",
        "{explorer} shields eyes against stinging grit while crossing sun-baked salt pans stripped bare of life.",
        "{explorer} marches over scorched desert hardpan strewn with sun-warped alloy plates and thorny scrub.",
        "{explorer} endures dry, furnace-hot winds rolling endlessly across cracked clay basins and fused rock.",
    ),
    "water_areas": (
        "{explorer} picks along mossy causeways and tangled cypress roots above dark, sluggish backwaters.",
        "{explorer} skirts a misty expanse of brackish lagoons where half-sunken barges jut like rusted ribs.",
        "{explorer} wades past reed-choked shallows and iridescent oil slicks rippling across a broad river bend.",
        "{explorer} navigates slick mudbanks and collapsed bridge piers spanning slow, algae-stained currents.",
        "{explorer} follows damp levee ridges above flooded lowlands humming with oversized marsh insects.",
        "{explorer} balances over slick stone embankments beside wide, murky waters hiding ancient sunken pylons.",
    ),
    "ruins": (
        "{explorer} weaves down canyons of gutted concrete towers, tangled rebar, and shattered plazas of the Ancients.",
        "{explorer} steps over buckled asphalt and corroded transit rails inside a vast, silent metropolis of dust.",
        "{explorer} navigates echoing arcade vaults and collapsed overpasses plastered with faded, unreadable signage.",
        "{explorer} threads through jagged brickwork and jagged duralloy girders where wind moans like a warning siren.",
        "{explorer} picks across rubble-choked avenues lined with hollow skyscrapers leaning at impossible angles.",
        "{explorer} moves cautiously past sealed blast shutters and tumbled statuary in the skeletal heart of the ruins.",
    ),
    "radioactive_zones": (
        "{explorer} enters a stark Deathland of fused green trinitite glass where the air tastes sharply of copper.",
        "{explorer} crosses a lifeless blast basin where pale blue Cherenkov wisps shimmer inside cracked craters.",
        "{explorer} treads gingerly over vitrified slag ridges while stray static makes every hair stand on end.",
        "{explorer} pushes through ash-gray fallout drifts where warped metal skeletons glow faintly in the gloom.",
        "{explorer} traverses a blistered hot zone devoid of birdsong, guided only by the frantic ticking of unseen radiation.",
        "{explorer} skirts blackened fissure pits venting warm, acrid vapor across a sterile radioactive scar.",
    ),
}

POI_ARRIVAL_TEMPLATES: dict[str, tuple[str, ...]] = {
    "settlement": (
        "Ahead, timber palisades, cookfire smoke, and guarded barter gates mark a thriving wasteland settlement.",
        "Through the haze rise the patched roofs, windmills, and banner poles of a frontier settlement.",
        "Lanterns and voices greet the trail ahead: a walled settlement offering trade, rumor, and temporary shelter.",
        "A ring of salvaged sheet-metal walls and sentry towers announces a bustling human and mutant settlement.",
        "Well-worn cart tracks converge on a fortified trading settlement anchored beside clean water.",
    ),
    "ruin_cache": (
        "Half-buried beneath collapsed masonry, a cracked vault hatch hints at an untouched Ancient ruin cache.",
        "Beneath a tilted concrete slab, intact storage lockers gleam with the promise of pre-Cataclysm salvage.",
        "A breach in a weather-sealed service corridor exposes a dusty supply cache forgotten since the Shadow Years.",
        "Peering past rusted security grilles, sharp eyes spot stacked polymer crates inside a hidden ruin cache.",
        "An intact emergency bulkhead stands ajar in the rubble, beckoning toward a promising Ancient cache.",
    ),
    "alliance_outpost": (
        "Painted sigils and watchful sentries atop a fortified ridge reveal a covert Cryptic Alliance outpost.",
        "A guarded relay bunker flies subtle faction insignia, marking an active Cryptic Alliance field post.",
        "Concealed barricades and coded beacon flashes warn that a Cryptic Alliance outpost controls this hex.",
        "Armed lookouts peer from sandbagged embrasures draped in the unmistakable colors of a Cryptic Alliance outpost.",
        "A camouflaged garrison and radio mast stand ready here, serving as a regional Cryptic Alliance stronghold.",
    ),
    "rad_hotspot": (
        "The ground ahead shimmers with fused slag and sickly luminescence: a fierce radioactive hotspot pulses here.",
        "A cracked containment drum leaks faint blue haze into the soil, marking a perilous radiation hotspot.",
        "Every metal buckle tingles as invisible fallout surges from a shattered reactor shard embedded nearby.",
        "Blistered stone and dead, chalk-white weeds ring a lethal hotspot still burning with Ancient isotopes.",
        "Heatless emerald shimmer clings to a sunken blast pit, warning of an intense radioactive hotspot.",
    ),
    "medical_bunker": (
        "A faded crimson cross over a recessed duralloy airlock identifies an intact Ancient medical bunker.",
        "Sterile white tile glints behind an unbroken glass vestibule: a pre-Cataclysm triage and medical bunker.",
        "Amber emergency strips still pulse weakly along a subterranean hatch marked for Ancient medical support.",
        "Beneath an overgrown dome, hums of surviving backup power rise from a hidden Ancient medical bunker.",
        "Clean air vents and embossed caduceus plates reveal an old-world clinical bunker spared the worst of the fire.",
    ),
    "vault_objective": (
        "Colossal blast doors stamped with pre-Cataclysm seal codes tower ahead: the legendary Ancient Vault objective!",
        "Beacon spires pierce the sky above a titanium threshold, signaling arrival at the coveted Vault objective!",
        "The ground vibrates with deep dormant turbines beneath a monumental sealed entryway: the target Ancient Vault!",
        "Weathered security pylons flank a pristine subterranean lock leading straight into the fabled Vault objective!",
        "At last, the charted coordinates lock onto an unbroken Ancient Vault complex gleaming beneath the wasteland!",
    ),
}

TRAVEL_ROBOT_CAMEOS: tuple[str, ...] = (
    "{robot} sweeps the perimeter with infrared optics and reports clear footing along the flank.",
    "Moving silently ahead, {robot} scans buried scrap with its sensor mast and flags hidden pitfalls.",
    "{robot} pivots its turret left and right, tracking windborne spores and distant movement for {explorer}.",
    "With a soft whir of drive motors, {robot} checks local radiation bands and relays safe bearings to {explorer}.",
    "{robot} paces effortlessly across the rough ground, keeping its defensive chassis angled toward the blind approaches.",
)


_WEATHER_TRAVEL_FLAIR: dict[str, str] = {
    "dust_squall": "Blowing amber dust masks footsteps and blurs distant silhouettes.",
    "spore_drift": "Luminous mutant spores drift lazily across every trail marker.",
    "acid_drizzle": "Thin coppery acid rain hisses against pack straps and weathered steel.",
    "ion_static": "Charged green clouds crackle overhead, waking faint static in buried Ancient relays.",
    "phosphor_fog": "Pale phosphorescent fog curls around broken beams, hiding every ambush lane.",
}


def narrate_hex_travel(
    explorer_name: str,
    terrain: str,
    watch_label: str,
    poi_kind: str | None = None,
    robot_name: str | None = None,
    rng: random.Random | None = None,
    *,
    species: str | None = None,
    signature_mutation: str | None = None,
    weather_id: str | None = None,
) -> str:
    """Return 1978 Gamma World hex-travel narration across terrain, watch, POI, and robot cameo."""
    gen = _rng(rng)
    explorer = (explorer_name or "").strip() or "the explorer"
    terrain_key = _normalize_key(terrain, TERRAIN_TYPES, "clear")
    watch_key = _normalize_watch(watch_label)

    watch_clause = _pick(WATCH_ATMOSPHERE_TEMPLATES[watch_key], gen)
    travel_clause = _pick(TERRAIN_TRAVEL_TEMPLATES[terrain_key], gen).format(
        explorer=explorer,
    )
    parts = [_sentence_case(f"{watch_clause}, {travel_clause}")]

    if weather_id and weather_id in _WEATHER_TRAVEL_FLAIR:
        parts.append(_WEATHER_TRAVEL_FLAIR[weather_id])

    sp = (species or "").strip()
    mut = (signature_mutation or "").strip()
    if sp:
        parts.append(f"{explorer}'s sharp {sp} senses catch subtle shifts along the verge.")
    elif mut:
        parts.append(f"Ever alert, {explorer} keeps {mut} poised at a hair-trigger.")

    if poi_kind:
        poi_key = _normalize_key(poi_kind, POI_KINDS, "")
        if poi_key in POI_ARRIVAL_TEMPLATES:
            parts.append(_sentence_case(_pick(POI_ARRIVAL_TEMPLATES[poi_key], gen)))

    robot = (robot_name or "").strip()
    if robot:
        parts.append(
            _sentence_case(
                _pick(TRAVEL_ROBOT_CAMEOS, gen).format(
                    explorer=explorer,
                    robot=robot,
                )
            )
        )

    return " ".join(parts)


# ---------------------------------------------------------------------------
# 3. Scavenge Templates (6 Outcomes + Robot Cameo)
# ---------------------------------------------------------------------------

SCAVENGE_TEMPLATES: dict[str, tuple[str, ...]] = {
    "relic": (
        "Prying open a corroded storage bulkhead in {terrain_desc}, {explorer} unearths {item} still wrapped in Ancient poly-foil!",
        "Deep beneath tumbled masonry in {terrain_desc}, {explorer} frees {item} from the dust of centuries!",
        "Clearing away vitrified rubble in {terrain_desc}, {explorer}'s gloved hands close around an intact {item}!",
        "Inside a jammed maintenance locker amid {terrain_desc}, {explorer} recovers {item} with its casing remarkably preserved!",
        "Following a glint of untarnished alloy in {terrain_desc}, {explorer} salvages {item} from the Shadow Years!",
        "Behind a collapsed access panel in {terrain_desc}, {explorer} discovers {item}, humming faintly with dormant promise!",
    ),
    "domars": (
        "Rifling a weathered strongbox in {terrain_desc}, {explorer} recovers {domars} shining gold domars!",
        "Beneath a loose floorplate in {terrain_desc}, {explorer} scoops up a heavy leather pouch holding {domars} domars!",
        "Sifting through a ruined trader's pack amid {terrain_desc}, {explorer} salvages {domars} stamped domars!",
        "A rusted cash tube wedged inside {terrain_desc} yields {domars} gleaming domars into {explorer}'s purse!",
        "Digging beside a forgotten marker post in {terrain_desc}, {explorer} unearths a hidden stash of {domars} domars!",
        "Inside a skeletal courier's satchel in {terrain_desc}, {explorer} claims {domars} minted domars!",
    ),
    "supplies": (
        "Searching a dry alcove in {terrain_desc}, {explorer} gathers {item} fit for the long trail ahead.",
        "From an unbroken travel crate amid {terrain_desc}, {explorer} salvages {item} still sealed against the dust.",
        "Scouring {terrain_desc} with practiced wasteland eyes, {explorer} packs away fresh {item}.",
        "Tucked inside a sheltered culvert in {terrain_desc}, {explorer} finds usable {item} left by past wanderers.",
        "Careful rummaging through {terrain_desc} rewards {explorer} with a welcome cache of {item}.",
        "A bolted utility case half-buried in {terrain_desc} provides {explorer} with serviceable {item}.",
    ),
    "nothing": (
        "{explorer} combs through {terrain_desc} for a solid hour, turning up only rusted scrap and blowing ash.",
        "Every locker and crevice {explorer} probes in {terrain_desc} has already been picked clean by earlier scavengers.",
        "Broken glass, crumbled plastic, and empty casings are all {explorer} finds scattered across {terrain_desc}.",
        "Despite careful searching through {terrain_desc}, {explorer} comes away empty-handed as the wind shifts.",
        "{explorer} pries open corroded wreckage in {terrain_desc}, only to find dust, spider husks, and worthless slag.",
        "Time slips away in {terrain_desc} while {explorer} turns over dead machinery yielding nothing worth carrying.",
    ),
    "ambush": (
        "As {explorer} digs into {terrain_desc}, loose rubble clatters—lurking wasteland predators spring an ambush!",
        "The salvage in {terrain_desc} was bait! Shadows erupt from cover straight toward {explorer}!",
        "A shifted beam in {terrain_desc} alerts hidden raiders, snapping the silence into a sudden ambush on {explorer}!",
        "Before {explorer} can pocket a single scrap in {terrain_desc}, snarling foes burst from the surrounding gloom!",
        "Eyes flare in the dark crevices of {terrain_desc} as concealed stalkers lunge out to ambush {explorer}!",
        "Scavenging in {terrain_desc} wakes a territorial nest—hostile silhouettes converge swiftly on {explorer}!",
    ),
    "hazard": (
        "Prying a jammed housing in {terrain_desc}, {explorer} triggers a hiss of toxic vapor and unstable fallout!",
        "Rotten decking collapses underfoot in {terrain_desc}, unleashing a sudden shower of jagged debris and chemical residue onto {explorer}!",
        "An ancient pressure cylinder ruptures in {terrain_desc}, forcing {explorer} to recoil from a blistering environmental hazard!",
        "Disturbing buried canisters in {terrain_desc} cracks a corroded seal and bathes the immediate area around {explorer} in danger!",
        "A hairline trip-seal snaps inside {terrain_desc}, venting searing fumes and hot static across {explorer}'s path!",
        "The ruin floor groans in {terrain_desc} as a hidden pocket of caustic sludge and radiation erupts beside {explorer}!",
    ),
}

SCAVENGE_ROBOT_CAMEOS: tuple[str, ...] = (
    "{robot} sweeps the wreckage with a metallic probe, flagging dense alloy pockets for {explorer}.",
    "{robot}'s diagnostic lamp cuts cleanly through the dust, illuminating every recessed shelf.",
    "With steady manipulator claws, {robot} lifts heavy debris slabs out of {explorer}'s way.",
    "{robot} cross-checks serial stamps in its memory banks while scanning the surrounding scrap.",
    "Hovering close behind {explorer}, {robot} maintains a watchful telemetry sweep during the salvage.",
)


def narrate_scavenge(
    explorer_name: str,
    terrain: str,
    outcome: str,
    item_label: str | None = None,
    domars: int = 0,
    robot_name: str | None = None,
    rng: random.Random | None = None,
) -> str:
    """Return 1978 Gamma World narration for a scavenging attempt."""
    gen = _rng(rng)
    explorer = (explorer_name or "").strip() or "the explorer"
    terrain_key = _normalize_key(terrain, TERRAIN_TYPES, "ruins")
    terrain_desc = _TERRAIN_DESCRIPTORS[terrain_key]
    outcome_key = _normalize_key(outcome, SCAVENGE_OUTCOMES, "nothing")
    default_item = "an Ancient relic" if outcome_key == "relic" else "trail supplies"
    item = (item_label or "").strip() or default_item
    domar_count = max(0, int(domars))

    base = _sentence_case(
        _pick(SCAVENGE_TEMPLATES[outcome_key], gen).format(
            explorer=explorer,
            terrain_desc=terrain_desc,
            item=item,
            domars=domar_count,
        )
    )
    robot = (robot_name or "").strip()
    if robot:
        cameo = _sentence_case(
            _pick(SCAVENGE_ROBOT_CAMEOS, gen).format(
                explorer=explorer,
                robot=robot,
            )
        )
        return f"{base} {cameo}"
    return base


# ---------------------------------------------------------------------------
# 4. Cryptic Alliance Encounter Templates (3 Attitude Bands + Secret Sign)
# ---------------------------------------------------------------------------

ALLIANCE_ENCOUNTER_TEMPLATES: dict[str, tuple[str, ...]] = {
    "friendly": (
        "Envoys of {alliance} lower their weapons and greet {explorer} with warm camaraderie beneath faded guild banners.",
        "Patrol scouts bearing the mark of {alliance} clasp wrists with {explorer}, offering trail lore and safe passage.",
        "Recognizing a kindred spirit in the waste, agents of {alliance} welcome {explorer} beside their camp brazier.",
        "An officer of {alliance} signals stand-down and invites {explorer} to trade news, maps, and clean water.",
        "Figures cloaked in the colors of {alliance} step out openly, saluting {explorer} as a trusted ally of the road.",
        "Members of {alliance} share rations and crisp sector intelligence with {explorer} in genuine fellowship.",
    ),
    "cautious": (
        "Operatives of {alliance} keep hands near holstered blasters while sizing up {explorer} from behind cover.",
        "A watchful patrol of {alliance} halts {explorer} at spear-length, demanding intent before yielding the trail.",
        "Hooded lookouts of {alliance} study {explorer} through cracked field glasses, neither attacking nor trusting yet.",
        "Spokesmen for {alliance} hold a guarded perimeter around {explorer}, weighing every word with practiced suspicion.",
        "Sentries of {alliance} fan out across the rubble, keeping {explorer} under cool, calculating scrutiny.",
        "Riders wearing the subdued emblem of {alliance} rein in warily, testing {explorer}'s nerve and allegiances.",
    ),
    "hostile": (
        "Zealots of {alliance} level gleaming weapons at {explorer}, snarling threats across the shattered stone!",
        "With grim battle cries, a strike squad of {alliance} closes ranks to bar {explorer}'s path by force!",
        "Enforcers of {alliance} denounce {explorer} on sight, snapping power cells hot with unmistakable malice!",
        "Rival agents of {alliance} surge from the ruins, blades and Ancient tubes trained squarely on {explorer}!",
        "No parley is offered as hard-eyed cadres of {alliance} declare {explorer} an enemy of their creed!",
        "A harsh warning whistle brings {alliance} troopers out of ambush, weapons locked grimly onto {explorer}!",
    ),
}

SECRET_SIGN_TEMPLATES: tuple[str, ...] = (
    "A subtle flash of the secret sign ({sign}) passes between them, shifting the hidden geometry of the meeting.",
    "At the quiet exchange of the countersign ({sign}), knowing glances flicker beneath battered hoods.",
    "Tracing the whispered recognition mark ({sign}), {explorer} signals awareness of {alliance}'s clandestine rites.",
    "Mention of the secret sign ({sign}) draws an immediate, sharp reaction from {alliance}'s senior envoy.",
    "Displaying the coded token ({sign}) proves {explorer} is no naive wanderer in {alliance} territory.",
)


def narrate_alliance_encounter(
    explorer_name: str,
    alliance_name: str,
    attitude_band: str,
    secret_sign: str | None = None,
    rng: random.Random | None = None,
) -> str:
    """Return 1978 Gamma World narration for a Cryptic Alliance encounter."""
    gen = _rng(rng)
    explorer = (explorer_name or "").strip() or "the explorer"
    alliance = (alliance_name or "").strip() or "the Cryptic Alliance"
    band = _normalize_key(attitude_band, ALLIANCE_ATTITUDE_BANDS, "cautious")

    base = _sentence_case(
        _pick(ALLIANCE_ENCOUNTER_TEMPLATES[band], gen).format(
            explorer=explorer,
            alliance=alliance,
        )
    )
    sign = (secret_sign or "").strip()
    if sign:
        sign_clause = _sentence_case(
            _pick(SECRET_SIGN_TEMPLATES, gen).format(
                explorer=explorer,
                alliance=alliance,
                sign=sign,
            )
        )
        return f"{base} {sign_clause}"
    return base


# ---------------------------------------------------------------------------
# 5. Parley, Evade, and Stage Override Templates
# ---------------------------------------------------------------------------

PARLEY_OR_EVADE_TEMPLATES: dict[tuple[str, bool], tuple[str, ...]] = {
    ("parley", True): (
        "{explorer} raises open hands and speaks with cool wasteland diplomacy, convincing {target} to stand down peacefully.",
        "Through steady voice and shrewd barter talk, {explorer} wins cautious respect from {target} and averts bloodshed.",
        "{explorer} reads {target}'s posture accurately, offering crisp terms that turn a tense standoff into safe passage.",
        "Calm negotiation carries the day as {explorer} persuades {target} that cooperation pays better than a firefight.",
        "With sharp wit and unshaken poise, {explorer} talks {target} off the trigger and secures an orderly truce.",
        "{explorer} invokes old frontier custom and deftly eases the standoff, leaving {target} satisfied to let the trail open.",
    ),
    ("parley", False): (
        "{explorer}'s attempt at parley falls flat—{target} spits in the dust and refuses every peaceful overture!",
        "Despite {explorer}'s steady appeal, {target} narrows suspicious eyes and rejects negotiations outright!",
        "Words cannot bridge the chasm: {target} answers {explorer}'s diplomacy with raised weapons and open hostility!",
        "{explorer}'s silver-tongued pitch misses the mark, only sharpening {target}'s hunger for a fight!",
        "A misunderstood gesture ruins the parley as {target} snarls a challenge back at {explorer}!",
        "{target} laughs harshly at {explorer}'s truce offer and closes ground with unmistakable hostile intent!",
    ),
    ("evade", True): (
        "{explorer} melts into broken cover and slips cleanly past {target} without snapping a single twig.",
        "Timing the shift in wind and shadow, {explorer} ghosts around {target}'s perimeter unseen.",
        "{explorer} drops low behind a crumbling culvert and circles wide, leaving {target} scanning empty dust.",
        "With seasoned wilderness stealth, {explorer} breaks contact cleanly and fades beyond {target}'s reach.",
        "{explorer} uses a rubble ridge to mask every step, outdistancing {target} before alarm can spread.",
        "Moving like a desert phantom, {explorer} slips through a blind ravine and evades {target} completely.",
    ),
    ("evade", False): (
        "Loose gravel betrays {explorer}'s boot—{target} whips around and locks straight onto the fleeing trail!",
        "{explorer} darts for cover, but {target} cuts off the flanking ridge and forces a confrontation!",
        "A sudden metallic scrape gives away {explorer}'s route, drawing {target} surging in hot pursuit!",
        "There is nowhere left to hide as {target} spots {explorer} crossing the open gap and closes fast!",
        "{explorer}'s dash through the brush kicks up telltale dust, bringing {target} barreling straight onto their heels!",
        "Sharp senses defeat stealth: {target} intercepts {explorer}'s escape vector before distance can be won!",
    ),
    ("stage_override", True): (
        "{explorer} keys an Ancient command sequence—indicator lamps shift green and {target} stands down under stage override!",
        "Broadcasting a crisp pre-Cataclysm authority code, {explorer} overrides {target}'s protocols and clears the zone!",
        "{explorer} flashes a salvaged security pass and recites the master cadence, forcing {target} to yield control!",
        "Ancient relays click obediently as {explorer}'s signal override pacifies {target} and opens the way forward!",
        "With deft manipulation of old-world frequencies, {explorer} triggers a clean stage override that neutralizes {target}!",
        "{explorer} hits the master lockout command in time—{target} freezes, chimes confirmation, and grants passage!",
    ),
    ("stage_override", False): (
        "Red fault lamps strobe fiercely as {explorer}'s override code fails, provoking {target} into full alert!",
        "Static garbles {explorer}'s Ancient command sequence, and {target} rejects the spoofed authorization!",
        "A harsh klaxon buzzes—{target} flags {explorer}'s stage override as an unauthorized intrusion!",
        "The salvaged passkey sparks uselessly, leaving {explorer} exposed as {target} ignores the override!",
        "{explorer} punches in the emergency cadence, only for {target} to lock out the console and escalate!",
        "Corrupted clearance headers ruin the gambit as {target} shrugs off {explorer}'s attempted stage override!",
    ),
}


def narrate_parley_or_evade(
    explorer_name: str,
    action: str,
    target_name: str,
    succeeded: bool,
    rng: random.Random | None = None,
) -> str:
    """Return 1978 Gamma World narration for parley, evasion, or stage override attempts."""
    gen = _rng(rng)
    explorer = (explorer_name or "").strip() or "the explorer"
    target = (target_name or "").strip() or "the wasteland threat"
    action_key = _normalize_key(action, PARLEY_ACTIONS, "parley")
    templates = PARLEY_OR_EVADE_TEMPLATES[(action_key, bool(succeeded))]
    return _sentence_case(
        _pick(templates, gen).format(
            explorer=explorer,
            target=target,
        )
    )


# ---------------------------------------------------------------------------
# 6. Camp & Rest Templates
# ---------------------------------------------------------------------------

CAMP_SAFE_HAVEN_TEMPLATES: tuple[str, ...] = (
    "Behind barred gates and warm lantern light, {explorer} enjoys deep, unhurried rest in a true safe haven.",
    "Sheltered within secure walls far from wasteland stalkers, {explorer} mends gear and sleeps soundly until dawn.",
    "Clean water, hot stew, and trusted sentries let {explorer} recover strength inside the safe haven.",
    "Inside the fortified refuge, {explorer} finally unbuckles battered armor and lets aching muscles mend.",
    "Safe from fallout wind and night raiders, {explorer} rests peacefully inside the sanctuary's sturdy perimeter.",
)

CAMP_WILD_TEMPLATES: tuple[str, ...] = (
    "{explorer} pitches a low, smokeless camp tucked inside {terrain_desc}, banking coals against the chill.",
    "Finding a windbreak amid {terrain_desc}, {explorer} wraps in a bedroll and snatches watchful wasteland sleep.",
    "Beneath silent stars over {terrain_desc}, {explorer} binds minor scrapes and rests beside a shielded ember pit.",
    "{explorer} strings trip-wires around a sheltered hollow in {terrain_desc} and steals precious hours of recovery.",
    "Listening to the distant night chorus of {terrain_desc}, {explorer} hunkers down to recover endurance for tomorrow's march.",
)

CAMP_AMBUSH_TEMPLATES: tuple[str, ...] = (
    "Rest shatters abruptly in {terrain_desc} as prowling raiders rush {explorer}'s camp out of the gloom!",
    "A snapped trip-cord jolts {explorer} awake in {terrain_desc}—shadowy predators have crept inside camp perimeter!",
    "Dying embers flare over bared fangs as a midnight ambush erupts straight into {explorer}'s bivouac in {terrain_desc}!",
    "Sleep is cut short in {terrain_desc} when hostile silhouettes burst past the camp rocks toward {explorer}!",
    "Before {explorer} can finish the night watch in {terrain_desc}, savage attackers crash into the camp!",
)

CAMP_HEAL_SUFFIXES: tuple[str, ...] = (
    "Bandages and deep sleep restore {healed} HP.",
    "By morning, {explorer} has recovered {healed} HP.",
    "Steady rest knits bruises and regains {healed} HP.",
    "Refreshed and steadied, {explorer} recovers {healed} HP.",
)

CAMP_ROBOT_WATCH_CAMEOS: tuple[str, ...] = (
    "{robot} stands tireless sentry at the camp edge, sweeping the darkness with silent infrared lenses.",
    "Perched motionless on a boulder, {robot} monitors perimeter sensors all night so {explorer} can sleep.",
    "{robot} runs low-power diagnostic patrols around the bivouac, keeping every approach covered.",
    "Glowing optical sensors narrow in the gloom as {robot} takes every watch shift without complaint.",
    "{robot} links its acoustic array to the perimeter, guarding {explorer}'s rest until first light.",
)

CAMP_ROBOT_AMBUSH_CAMEOS: tuple[str, ...] = (
    "{robot}'s proximity siren blares a split second before impact, buying {explorer} precious time to grab weapons!",
    "{robot} pivots smoothly into the breach, spotlighting the ambushers with dazzling searchlamps!",
    "With servos whining hot, {robot} intercepts the lead rush and shouts tactical bearings to {explorer}!",
    "{robot}'s thermal alarm chimes sharply, rousing {explorer} just as the ambush strikes!",
    "{robot} snaps its chassis between the camp and the dark, shielding {explorer} from the first lunge!",
)


def narrate_camp_rest(
    explorer_name: str,
    terrain: str,
    healed_hp: int,
    robot_name: str | None = None,
    safe_haven: bool = False,
    ambushed: bool = False,
    rng: random.Random | None = None,
) -> str:
    """Return 1978 Gamma World narration for camping, safe-haven rest, or camp ambush."""
    gen = _rng(rng)
    explorer = (explorer_name or "").strip() or "the explorer"
    terrain_key = _normalize_key(terrain, TERRAIN_TYPES, "clear")
    terrain_desc = _TERRAIN_DESCRIPTORS[terrain_key]
    healed = max(0, int(healed_hp))

    if ambushed:
        base = _sentence_case(
            _pick(CAMP_AMBUSH_TEMPLATES, gen).format(
                explorer=explorer,
                terrain_desc=terrain_desc,
            )
        )
    elif safe_haven:
        base = _sentence_case(
            _pick(CAMP_SAFE_HAVEN_TEMPLATES, gen).format(
                explorer=explorer,
                terrain_desc=terrain_desc,
            )
        )
    else:
        base = _sentence_case(
            _pick(CAMP_WILD_TEMPLATES, gen).format(
                explorer=explorer,
                terrain_desc=terrain_desc,
            )
        )

    parts = [base]
    if not ambushed and healed > 0:
        parts.append(
            _sentence_case(
                _pick(CAMP_HEAL_SUFFIXES, gen).format(
                    explorer=explorer,
                    healed=healed,
                )
            )
        )

    robot = (robot_name or "").strip()
    if robot:
        robot_bank = CAMP_ROBOT_AMBUSH_CAMEOS if ambushed else CAMP_ROBOT_WATCH_CAMEOS
        parts.append(
            _sentence_case(
                _pick(robot_bank, gen).format(
                    explorer=explorer,
                    robot=robot,
                )
            )
        )

    return " ".join(parts)


# ---------------------------------------------------------------------------
# 7. Radiation Matrix Event Templates
# ---------------------------------------------------------------------------

RADIATION_SERUM_TEMPLATES: tuple[str, ...] = (
    "Anti-Radiation Serum surges through {explorer}'s veins, chelating Intensity {intensity} fallout before a single cell can burn!",
    "Protected by freshly injected Anti-Radiation Serum, {explorer} walks calmly through Intensity {intensity} radiation unscathed!",
    "The silver-blue Anti-Radiation Serum binds every stray isotope as Intensity {intensity} rays wash harmlessly over {explorer}!",
    "Geiger needles scream at Intensity {intensity}, yet Anti-Radiation Serum shields {explorer}'s marrow from all harm!",
    "Ancient pharmacology holds fast: Anti-Radiation Serum neutralizes the Intensity {intensity} dose striking {explorer}!",
)

RADIATION_TEMPLATES: dict[str, tuple[str, ...]] = {
    "immune": (
        "Intensity {intensity} gamma flux washes straight over {explorer} without leaving so much as a scorch mark.",
        "Hardened biology and wasteland resilience render {explorer} wholly immune to the Intensity {intensity} radiation burst.",
        "Even as dust glows faintly with Intensity {intensity} isotopes, {explorer} feels nothing at all.",
        "Deadly Intensity {intensity} rays bounce harmlessly off {explorer}'s impervious physiology.",
        "{explorer} strides straight through an Intensity {intensity} hot pocket, completely untouched by the fallout.",
    ),
    "no_effect": (
        "{explorer} endures an Intensity {intensity} radiation wash with iron constitution, suffering no ill effect.",
        "The invisible bite of Intensity {intensity} fallout sweeps past {explorer}, leaving healthy tissue unharmed.",
        "A brief wave of Intensity {intensity} static prickles {explorer}'s skin, then fades without inflicting damage.",
        "{explorer}'s tough wasteland constitution shrugs off the Intensity {intensity} radiation spike cleanly.",
        "Meters spike briefly to Intensity {intensity}, yet {explorer} emerges unscathed and steady on their feet.",
    ),
    "damage": (
        "Searing Intensity {intensity} radiation scorches {explorer}'s marrow, inflicting {damage} HP of acute burn!",
        "A nauseating flash of Intensity {intensity} gamma rays hammers {explorer} for {damage} HP of radiation sickness!",
        "Invisible isotopes tear through {explorer} at Intensity {intensity}, draining {damage} HP in a wave of metallic fever!",
        "Blistering Intensity {intensity} fallout washes over {explorer}, dealing {damage} HP of punishing cellular damage!",
        "{explorer} staggers as Intensity {intensity} radiation spikes across the zone, taking {damage} HP of raw trauma!",
        "A harsh Intensity {intensity} burst cooks exposed skin and weakens {explorer} by {damage} HP!",
    ),
    "mutation": (
        "Intensity {intensity} gamma fire rewrites {explorer}'s chromosomes—seeds of {mutation} begin stirring deep within!",
        "Bathing in Intensity {intensity} radiation triggers a wild genetic cascade in {explorer}: {mutation} takes root!",
        "Struck by Intensity {intensity} mutagenic rays, {explorer} shudders as {mutation} awakens along altered DNA strands!",
        "Unstable Intensity {intensity} fallout warps {explorer}'s biology, sparking the emergence of {mutation}!",
        "A vivid tingling surge accompanies the Intensity {intensity} exposure as {mutation} begins forming inside {explorer}!",
    ),
    "defect": (
        "Cruel Intensity {intensity} fallout twists {explorer}'s genes—barely surviving the lethal flux, {explorer} suffers the defect {mutation}!",
        "Intensity {intensity} radiation ravages {explorer}'s cellular code, sparing life at the grim price of {mutation}!",
        "Pulled back from the brink of an Intensity {intensity} dose, {explorer} is scarred by the genetic defect {mutation}!",
        "Brutal Intensity {intensity} isotopes warp {explorer}'s body into a painful new flaw: {mutation}!",
        "Survival against Intensity {intensity} gamma burn comes dearly as {mutation} scars {explorer}'s genetic makeup!",
    ),
    "death": (
        "Overwhelming Intensity {intensity} radiation incinerates {explorer}'s cells in seconds—the Deathland claims another wanderer!",
        "Blinding Intensity {intensity} gamma flux collapses {explorer} to the fused glass, fatally overwhelmed by atomic fire!",
        "No constitution can withstand the lethal Intensity {intensity} surge as {explorer} falls lifeless amid the fallout!",
        "An unforgiving Intensity {intensity} wave sweeps through {explorer}, snuffing out life in a grim flash of Shadow Years fury!",
        "Struck squarely by lethal Intensity {intensity} radiation, {explorer} drops silently into the glowing dust!",
    ),
}


def narrate_radiation_event(
    explorer_name: str,
    intensity: int,
    outcome: str,
    damage: int = 0,
    mutation_name: str | None = None,
    is_defect: bool = False,
    blocked_by_serum: bool = False,
    rng: random.Random | None = None,
) -> str:
    """Return 1978 Gamma World narration for a Radiation Matrix resolution."""
    gen = _rng(rng)
    explorer = (explorer_name or "").strip() or "the explorer"
    rad_intensity = max(1, int(intensity))
    dmg = max(0, int(damage))
    mut = (mutation_name or "").strip() or "a latent wasteland mutation"

    if blocked_by_serum:
        return _sentence_case(
            _pick(RADIATION_SERUM_TEMPLATES, gen).format(
                explorer=explorer,
                intensity=rad_intensity,
            )
        )

    outcome_key = _normalize_key(outcome, RADIATION_OUTCOMES, "no_effect")
    if outcome_key == "mutation" and is_defect:
        outcome_key = "defect"

    return _sentence_case(
        _pick(RADIATION_TEMPLATES[outcome_key], gen).format(
            explorer=explorer,
            intensity=rad_intensity,
            damage=dmg,
            mutation=mut,
        )
    )


# ---------------------------------------------------------------------------
# 8. Mutation Manifestation Templates
# ---------------------------------------------------------------------------

MUTATION_MANIFEST_TEMPLATES: dict[tuple[str, bool], tuple[str, ...]] = {
    ("physical", False): (
        "After days of feverish cellular remodeling, {explorer}'s body completes a dramatic shift—{mutation} has fully manifested!",
        "Bone, sinew, and dermal tissue surge with raw wasteland vitality as {explorer} awakens the physical mutation {mutation}!",
        "A sharp tremor ripples across {explorer}'s frame; when it passes, {mutation} stands unmistakably active!",
        "Gamma-born adaptation locks into place—{explorer} tests newly formed tissues and commands {mutation}!",
        "The dormant biological rewrite finishes its cycle, gifting {explorer} with the potent physical trait {mutation}!",
    ),
    ("mental", False): (
        "A dazzling chime rings inside {explorer}'s skull as dormant neural pathways ignite—{mutation} has fully awakened!",
        "Psionic static crackles around {explorer}'s temples while the mental mutation {mutation} snaps into razor focus!",
        "Thoughts expand beyond ordinary senses as {explorer}'s altered cortex unlocks {mutation}!",
        "Behind a brief flash of violet afterimages, {explorer} gains steady mastery over the mental power {mutation}!",
        "The week-long neural bloom crests in luminous clarity, granting {explorer} full use of {mutation}!",
    ),
    ("physical", True): (
        "With a wrenching spasm, corrupted DNA locks into flesh—{explorer} is now afflicted by the physical defect {mutation}!",
        "Radiation's bitter legacy matures in {explorer}'s body, leaving behind the unmistakable physical defect {mutation}!",
        "A grim wave of biological instability settles permanently over {explorer}, manifesting the defect {mutation}!",
        "Mutagenic scarring finishes its cruel work as {explorer}'s anatomy warps under {mutation}!",
        "No salve can halt the cellular flaw: {explorer} must now endure the physical defect {mutation}!",
    ),
    ("mental", True): (
        "Fractured synapses flare behind {explorer}'s eyes as the psychic defect {mutation} embeds itself permanently!",
        "A dissonant whisper echoes through {explorer}'s mind, signaling the full onset of the mental defect {mutation}!",
        "Altered neural tissue misfires harshly, saddling {explorer} with the troubling mental defect {mutation}!",
        "The latent gamma trauma finishes reshaping {explorer}'s psyche, manifesting {mutation}!",
        "Cold psychic static settles over {explorer}'s thoughts as the mental defect {mutation} takes hold!",
    ),
}


def narrate_mutation_manifest(
    explorer_name: str,
    mutation_name: str,
    category: str,
    is_defect: bool = False,
    rng: random.Random | None = None,
) -> str:
    """Return 1978 Gamma World narration when a mutation or defect manifests."""
    gen = _rng(rng)
    explorer = (explorer_name or "").strip() or "the explorer"
    mutation = (mutation_name or "").strip() or "an unknown mutation"
    cat_lower = (category or "").strip().lower()
    cat_key = "mental" if "mental" in cat_lower or "psionic" in cat_lower else "physical"
    templates = MUTATION_MANIFEST_TEMPLATES[(cat_key, bool(is_defect))]
    return _sentence_case(
        _pick(templates, gen).format(
            explorer=explorer,
            mutation=mutation,
        )
    )


# ---------------------------------------------------------------------------
# 9. Poison Matrix Event Templates
# ---------------------------------------------------------------------------

POISON_TEMPLATES: dict[str, tuple[str, ...]] = {
    "immune": (
        "Intensity {intensity} {source} courses harmlessly off {explorer}, completely defeated by hardened immunity.",
        "{explorer}'s impervious biology breaks down the Intensity {intensity} {source} without a flicker of pain.",
        "Deadly Intensity {intensity} {source} finds zero purchase in {explorer}'s toxin-proof frame.",
        "Though Intensity {intensity} {source} would drop a lesser traveler, {explorer} shrugs it off untouched.",
        "Natural or mechanical immunity neutralizes the Intensity {intensity} {source} aimed at {explorer} on contact.",
    ),
    "no_effect": (
        "{explorer}'s iron constitution burns through the Intensity {intensity} {source} with no ill effect.",
        "A brief chill from the Intensity {intensity} {source} passes swiftly as {explorer}'s blood throws off the toxin.",
        "Steeling jaw and breath, {explorer} resists the Intensity {intensity} {source} cleanly.",
        "The Intensity {intensity} {source} stings for a heartbeat, yet {explorer} suffers no lasting harm.",
        "{explorer} spits out bitter bile and powers right through the Intensity {intensity} {source} unscathed.",
    ),
    "damage": (
        "Virulent Intensity {intensity} {source} scorches {explorer}'s bloodstream, inflicting {damage} HP of toxic agony!",
        "Veins throbbing with Intensity {intensity} {source}, {explorer} reels back and loses {damage} HP!",
        "The corrosive bite of Intensity {intensity} {source} wracks {explorer}'s muscles for {damage} HP of damage!",
        "Cold sweat breaks across {explorer}'s brow as Intensity {intensity} {source} deals {damage} HP of venom trauma!",
        "Nausea and fire lance through {explorer} from the Intensity {intensity} {source}, costing {damage} HP!",
        "Intensity {intensity} {source} tears painfully through {explorer}'s system, sapping {damage} HP!",
    ),
    "death_window": (
        "Lethal Intensity {intensity} {source} races toward {explorer}'s heart—only two frantic melee rounds remain to administer an antidote or Cur-In!",
        "{explorer} drops to one knee as fatal Intensity {intensity} {source} darkens their veins; two melee rounds remain before the toxin kills!",
        "Deadly Intensity {intensity} {source} grips {explorer}'s lungs in icy fire—antidote or Cur-In must be injected within two rounds!",
        "Vision tunneling from lethal Intensity {intensity} {source}, {explorer} faces a razor-thin two-round antidote window!",
        "Alarming tremors rack {explorer} under fatal Intensity {intensity} {source}; only two precious rounds stand between life and death!",
    ),
    "death": (
        "Unchecked Intensity {intensity} {source} stops {explorer}'s heart cold, claiming another soul for the savage wasteland!",
        "With no cure in time, lethal Intensity {intensity} {source} overcomes {explorer} in swift, grim silence!",
        "Blackened veins flare as Intensity {intensity} {source} finishes its deadly work, felling {explorer} permanently!",
        "{explorer} collapses motionless into the grit as fatal Intensity {intensity} {source} overwhelms their body!",
        "The ruthless Intensity {intensity} {source} runs its final course, extinguishing {explorer}'s life!",
    ),
}


def narrate_poison_event(
    explorer_name: str,
    intensity: int,
    outcome: str,
    damage: int = 0,
    source: str = "wasteland venom",
    rng: random.Random | None = None,
) -> str:
    """Return 1978 Gamma World narration for a Poison Matrix resolution."""
    gen = _rng(rng)
    explorer = (explorer_name or "").strip() or "the explorer"
    poison_intensity = max(1, int(intensity))
    dmg = max(0, int(damage))
    toxin_source = (source or "").strip() or "wasteland venom"
    outcome_key = _normalize_key(outcome, POISON_OUTCOMES, "no_effect")

    return _sentence_case(
        _pick(POISON_TEMPLATES[outcome_key], gen).format(
            explorer=explorer,
            intensity=poison_intensity,
            damage=dmg,
            source=toxin_source,
        )
    )


# ---------------------------------------------------------------------------
# 10. Antidote & Cur-In Treatment Templates
# ---------------------------------------------------------------------------

ANTIDOTE_CUR_IN_TEMPLATES: tuple[str, ...] = (
    "A gleaming Ancient Cur-In Dose hisses into {explorer}'s neck, instantly purging every trace of lethal venom with zero lasting harm!",
    "Miraculous pre-Cataclysm Cur-In floods {explorer}'s bloodstream, erasing the poison completely and steadying their pulse!",
    "The pressurized Cur-In ampoule works in seconds—toxic fever vanishes from {explorer} without a single point of residual shock!",
    "Ancient nano-reagents inside the Cur-In Dose dismantle the venom molecule by molecule, restoring {explorer} cleanly!",
    "Pressed against {explorer}'s vein, the Cur-In injector annihilates the lethal toxin in one crisp hiss!",
)

ANTIDOTE_MATCHED_SUCCESS_TEMPLATES: tuple[str, ...] = (
    "The exact-intensity antidote slams into {explorer}'s bloodstream, arresting the lethal poison at the cost of {damage} HP of violent shock!",
    "Perfectly matched to the toxin's intensity, the antidote breaks the venom's lethal grip on {explorer}, leaving {damage} HP of harsh systemic strain!",
    "A calibrated antidote dose counteracts the deadly poison in {explorer}'s veins, converting fatal collapse into {damage} HP of searing recovery pain!",
    "Timing the matched antidote cleanly saves {explorer}'s life, though the chemical clash inflicts {damage} HP of bruising trauma!",
    "The matched serum locks onto the venom just in time, pulling {explorer} back from death with {damage} HP of residual damage!",
)

ANTIDOTE_MISMATCHED_SUCCESS_TEMPLATES: tuple[str, ...] = (
    "Against steep odds, the mismatched antidote binds enough venom to save {explorer}, leaving {damage} HP of ragged shock!",
    "Though off-intensity, the emergency serum barely neutralizes the fatal poison in {explorer}'s blood at a punishing {damage} HP toll!",
    "A desperate mismatched injection sparks violent tremors, yet {explorer} pulls through the crisis with {damage} HP of toxic shock!",
    "Lucky wasteland chemistry prevails: the improvised antidote halts the lethal venom in {explorer} for {damage} HP of harsh fallout!",
    "The imperfect antidote fights the toxin to a narrow win, sparing {explorer}'s life while inflicting {damage} HP of fiery pain!",
)

ANTIDOTE_FAILED_TEMPLATES: tuple[str, ...] = (
    "The mismatched antidote fails to bind the virulent venom—the toxin surges unchecked through {explorer}!",
    "Too weak for the poison's fierce molecular bite, the antidote sputters uselessly as {explorer} falters!",
    "A grim hiss of empty glass: the incompatible serum cannot halt the lethal poison racing inside {explorer}!",
    "The emergency injection misses its biochemical match, leaving {explorer} at the mercy of the surging venom!",
    "Despite frantic treatment, the wrong-intensity antidote collapses under the toxin's strength in {explorer}'s veins!",
)


def narrate_antidote_treatment(
    explorer_name: str,
    succeeded: bool,
    converted_damage: int = 0,
    matched: bool = True,
    used_cur_in: bool = False,
    rng: random.Random | None = None,
) -> str:
    """Return 1978 Gamma World narration for Cur-In or Antidote field treatment."""
    gen = _rng(rng)
    explorer = (explorer_name or "").strip() or "the explorer"
    dmg = max(0, int(converted_damage))

    if used_cur_in:
        templates = ANTIDOTE_CUR_IN_TEMPLATES
    elif succeeded and matched:
        templates = ANTIDOTE_MATCHED_SUCCESS_TEMPLATES
    elif succeeded:
        templates = ANTIDOTE_MISMATCHED_SUCCESS_TEMPLATES
    else:
        templates = ANTIDOTE_FAILED_TEMPLATES

    return _sentence_case(
        _pick(templates, gen).format(
            explorer=explorer,
            damage=dmg,
        )
    )


# ---------------------------------------------------------------------------
# 11. Advanced Ancient Medical Device Templates
# ---------------------------------------------------------------------------

REJUV_CHAMBER_TEMPLATES: tuple[str, ...] = (
    "The crystal canopy of the Ancient Rejuvenation Chamber seals over {explorer} in a bath of golden restorative mist.",
    "Harmonic field coils hum inside the Rejuvenation Chamber as pre-Cataclysm cellular lasers knit {explorer} whole again.",
    "Emerald diagnostic beams sweep smoothly from head to toe while the Rejuvenation Chamber rebuilds {explorer}'s ravaged flesh.",
    "Warm bioluminescent vapor fills the Rejuvenation Chamber, erasing bruises, burns, and wasteland weariness from {explorer}.",
    "Ancient medical subroutines flare to life inside the Rejuvenation Chamber, flooding {explorer} with peak vitality.",
)

STASIS_ENTER_TEMPLATES: tuple[str, ...] = (
    "Frosted amber light locks over the Stasis Chamber as {explorer} slips into timeless suspended animation—every wound and toxin frozen in place.",
    "The Ancient Stasis Chamber chimes softly and halts the flow of time around {explorer}, pausing all biological decay.",
    "A silvery temporal field encapsulates {explorer} inside the Stasis Chamber, holding poison and radiation in absolute stillness.",
    "Breathing slows to zero inside the sealed Stasis Chamber as {explorer} enters crystalline suspension beyond time's reach.",
    "Diagnostic strips turn serene violet: {explorer} is safely suspended inside the Ancient Stasis Chamber.",
)

STASIS_EXIT_TEMPLATES: tuple[str, ...] = (
    "Amber stasis coils power down with a crisp sigh as the canopy lifts and {explorer} steps back into 2471 AD.",
    "Warmth returns to {explorer}'s limbs as the Stasis Chamber releases its temporal lock and revives normal time.",
    "Frost evaporates off the glass dome while {explorer} draws a sharp breath and emerges from suspended animation.",
    "With an orderly chime of Ancient relays, the Stasis Chamber cycles open and returns {explorer} to the waking world.",
    "Time resumes its march as the Stasis Chamber unseals, letting {explorer} climb out clear-headed and steady.",
)

LIFE_RAY_REVIVE_TEMPLATES: tuple[str, ...] = (
    "A blinding emerald beam from the Ancient Life Ray slams into {explorer}'s chest—heartbeats thunder back to life from death's threshold!",
    "Pure pre-Cataclysm biophotons pour from the Life Ray, yanking {explorer} back across the dark veil with a gasping breath!",
    "The Life Ray hums at full pitch and bathes {explorer} in golden radiance, miraculously reviving them from fatal collapse!",
    "Ozone and incandescent healing fire flash around {explorer} as the Life Ray restarts stalled life functions!",
    "Defying the grim laws of the wasteland, the Ancient Life Ray ignites {explorer}'s fading spark and pulls them back to the living!",
)

LIFE_RAY_HEAL_TEMPLATES: tuple[str, ...] = (
    "A focused emerald arc from the Ancient Life Ray washes across {explorer}, knitting deep wounds in an instant!",
    "Radiant biophotonic light pours from the Life Ray into {explorer}, surging fresh vitality through battered flesh!",
    "With a crystalline chime, the Life Ray sweeps {explorer} in golden beams that seal cuts and drive out shock!",
    "Ancient restorative emitters flare brightly as the Life Ray floods {explorer} with invigorating energy!",
    "A steady pulse of emerald light from the Life Ray restores {explorer}'s strength and steadies their pulse!",
)


def narrate_advanced_medical(
    explorer_name: str,
    device_mode: str,
    healed_hp: int = 0,
    cured_count: int = 0,
    revived: bool = False,
    entering_stasis: bool = True,
    rng: random.Random | None = None,
) -> str:
    """Return 1978 Gamma World narration for Ancient Rejuv-Chamber, Stasis, or Life Ray."""
    gen = _rng(rng)
    explorer = (explorer_name or "").strip() or "the explorer"
    mode = _normalize_key(device_mode, ADVANCED_MEDICAL_MODES, "rejuv_chamber")
    healed = max(0, int(healed_hp))
    cured = max(0, int(cured_count))

    if mode == "stasis_chamber":
        bank = STASIS_ENTER_TEMPLATES if entering_stasis else STASIS_EXIT_TEMPLATES
        return _sentence_case(_pick(bank, gen).format(explorer=explorer))

    if mode == "life_ray":
        bank = LIFE_RAY_REVIVE_TEMPLATES if revived else LIFE_RAY_HEAL_TEMPLATES
    else:
        bank = REJUV_CHAMBER_TEMPLATES

    base = _sentence_case(_pick(bank, gen).format(explorer=explorer))
    details: list[str] = []
    if healed > 0:
        details.append(f"{healed} HP restored")
    if cured > 0:
        hazard_word = "affliction" if cured == 1 else "afflictions"
        details.append(f"{cured} {hazard_word} purged")
    if details:
        return f"{base} ({', '.join(details)})."
    return base


# ---------------------------------------------------------------------------
# 12. Vault Objective Triumph Templates
# ---------------------------------------------------------------------------

VAULT_OBJECTIVE_TEMPLATES: tuple[str, ...] = (
    "Massive titanium tumblers groan aside—{explorer} crosses the threshold of the Ancient Vault hidden deep in {sector}!",
    "Cool, filtered air from before the Shadow Years greets {explorer} as the legendary Vault of {sector} finally unseals!",
    "Emergency strip-lights cascade awake down a pristine corridor as {explorer} claims the coveted Vault objective in {sector}!",
    "Standing triumphant beneath intact pre-Cataclysm emblems, {explorer} breaches the mythic Vault heart of {sector}!",
    "Centuries of wasteland grit fall away as heavy blast doors part before {explorer}, revealing the long-sought Vault of {sector}!",
    "Beacon relays chime in celebration while {explorer} steps past the outer airlock into the fabled Ancient Vault of {sector}!",
)

VAULT_ROBOT_CAMEOS: tuple[str, ...] = (
    "{robot} transmits an Ancient archival handshake, unlocking interior illumination along the gallery for {explorer}.",
    "Rolling proudly across the polished deck, {robot} scans the pristine consoles and confirms Vault integrity.",
    "{robot} emits a melodic pre-Cataclysm chime, recognizing architecture from its own distant era of manufacture.",
    "Optics gleaming beneath clean fluorescent light, {robot} maps the Vault corridors beside {explorer}.",
    "{robot} logs the historic breach in its memory core and takes up ceremonial escort beside {explorer}.",
)


def narrate_vault_objective(
    explorer_name: str,
    sector_name: str,
    robot_name: str | None = None,
    rng: random.Random | None = None,
) -> str:
    """Return 1978 Gamma World narration for breaching a sector's Ancient Vault objective."""
    gen = _rng(rng)
    explorer = (explorer_name or "").strip() or "the explorer"
    sector = (sector_name or "").strip() or "the Gamma Sector"
    base = _sentence_case(
        _pick(VAULT_OBJECTIVE_TEMPLATES, gen).format(
            explorer=explorer,
            sector=sector,
        )
    )
    robot = (robot_name or "").strip()
    if robot:
        cameo = _sentence_case(
            _pick(VAULT_ROBOT_CAMEOS, gen).format(
                explorer=explorer,
                robot=robot,
            )
        )
        return f"{base} {cameo}"
    return base


# ---------------------------------------------------------------------------
# 13. Expedition Return / Exit Templates
# ---------------------------------------------------------------------------

EXPEDITION_END_VICTORY_TEMPLATES: tuple[str, ...] = (
    "With the Vault of {sector} conquered after {days_label}, {explorer} marches back through the gates of Haven Outpost with salvaged relics and hard-won lore.",
    "After {days_label} across {sector}, {explorer} returns triumphant to Haven Outpost, pack heavy with pre-Cataclysm trophies and fresh frontier maps.",
    "Lanterns bob in greeting as {explorer} steps out of {sector} after {days_label}, the breached Vault now etched into wasteland legend.",
    "Dust-caked and victorious after {days_label} in {sector}, {explorer} stows the sector chart at Haven Outpost to rest, trade, and prepare for the next frontier.",
)

EXPEDITION_END_RETREAT_TEMPLATES: tuple[str, ...] = (
    "After {days_label} charting {sector}, {explorer} breaks trail back to Haven Outpost with every scrap of salvage, gear, and hard-earned experience intact.",
    "Calling an orderly halt after {days_label} in {sector}, {explorer} returns to Haven Outpost to tend gear, trade finds, and choose the next expedition.",
    "Folding the weathered chart of {sector} after {days_label}, {explorer} slips back behind the palisades of Haven Outpost ready to regroup.",
    "Wise explorers live to march again: after {days_label} in {sector}, {explorer} withdraws safely to Haven Outpost with all records and spoils preserved.",
)

EXPEDITION_END_ROBOT_CAMEOS: tuple[str, ...] = (
    "{robot} rolls faithfully through the outpost gate behind {explorer}, archiving the sector telemetry.",
    "Power cells humming low, {robot} follows {explorer} into shelter and enters standby maintenance mode.",
    "{robot} seals the cargo panniers and chimes confirmation that all salvaged records arrived safely with {explorer}.",
)


def narrate_expedition_end(
    explorer_name: str,
    sector_name: str,
    objective_completed: bool = False,
    days_elapsed: int = 1,
    robot_name: str | None = None,
    rng: random.Random | None = None,
) -> str:
    """Return 1978 Gamma World narration for ending an expedition and returning to base."""
    gen = _rng(rng)
    explorer = (explorer_name or "").strip() or "the explorer"
    sector = (sector_name or "").strip() or "the Gamma Sector"
    days = max(1, int(days_elapsed))
    days_label = f"{days} day" if days == 1 else f"{days} days"
    bank = EXPEDITION_END_VICTORY_TEMPLATES if objective_completed else EXPEDITION_END_RETREAT_TEMPLATES
    base = _sentence_case(
        _pick(bank, gen).format(
            explorer=explorer,
            sector=sector,
            days_label=days_label,
        )
    )
    robot = (robot_name or "").strip()
    if robot:
        cameo = _sentence_case(
            _pick(EXPEDITION_END_ROBOT_CAMEOS, gen).format(
                explorer=explorer,
                robot=robot,
            )
        )
        return f"{base} {cameo}"
    return base


# ---------------------------------------------------------------------------
# 14. Unified Survival Engine Hook (called by app/engine/survival.py)
# ---------------------------------------------------------------------------


def narrate_survival_event(
    event_key: str,
    *,
    rng: random.Random | None = None,
    **context: object,
) -> str:
    """Dispatch vivid 1978 Gamma World prose for survival.py hazards and medical protocols."""
    key = str(event_key or "").strip().lower()
    explorer = str(context.get("character_name") or "the explorer").strip() or "the explorer"
    gen = rng if rng is not None else random.Random(hash((key, explorer)) & 0xFFFFFFFF)

    if key == "radiation_immune":
        return narrate_radiation_event(
            explorer,
            int(context.get("intensity") or 8),
            "immune",
            blocked_by_serum=True,
            rng=gen,
        )
    if key.startswith("radiation_"):
        raw_out = key.removeprefix("radiation_")
        mapped = "defect" if raw_out == "mutational_defect" else raw_out
        rolled = context.get("rolled_mutation")
        mut_name = rolled.get("name") if isinstance(rolled, dict) else None
        is_def = bool(rolled.get("is_defect")) if isinstance(rolled, dict) else (mapped == "defect")
        return narrate_radiation_event(
            explorer,
            int(context.get("intensity") or 8),
            mapped,
            damage=int(context.get("damage_taken") or 0),
            mutation_name=str(mut_name) if mut_name else None,
            is_defect=is_def,
            rng=gen,
        )
    if key.startswith("poison_"):
        raw_out = key.removeprefix("poison_")
        mapped = "death_window" if raw_out == "paralytic" else raw_out
        return narrate_poison_event(
            explorer,
            int(context.get("intensity") or 8),
            mapped,
            damage=int(context.get("damage_taken") or 0),
            source=str(context.get("source") or "wasteland venom"),
            rng=gen,
        )
    if key == "antidote_cur_in":
        return narrate_antidote_treatment(
            explorer,
            succeeded=True,
            converted_damage=0,
            matched=True,
            used_cur_in=True,
            rng=gen,
        )
    if key in ("antidote_success", "antidote_failure"):
        p_int = int(context.get("poison_intensity") or 10)
        a_int = int(context.get("antidote_intensity") or p_int)
        return narrate_antidote_treatment(
            explorer,
            succeeded=(key == "antidote_success"),
            converted_damage=int(context.get("converted_damage") or 0),
            matched=(p_int == a_int),
            used_cur_in=False,
            rng=gen,
        )
    if key == "rejuv_chamber":
        return narrate_advanced_medical(
            explorer,
            "rejuv_chamber",
            healed_hp=int(context.get("hp_restored") or 0),
            cured_count=int(context.get("cleared_count") or 0),
            rng=gen,
        )
    if key in ("stasis_enter", "stasis_exit"):
        return narrate_advanced_medical(
            explorer,
            "stasis_chamber",
            entering_stasis=(key == "stasis_enter"),
            rng=gen,
        )
    if key in ("life_ray_revive", "life_ray_heal"):
        return narrate_advanced_medical(
            explorer,
            "life_ray",
            revived=bool(context.get("revived", key == "life_ray_revive")),
            rng=gen,
        )
    if key == "manifest_mutations":
        manifested = context.get("manifested_mutations")
        if isinstance(manifested, list) and manifested and isinstance(manifested[0], dict):
            first = manifested[0]
            return narrate_mutation_manifest(
                explorer,
                str(first.get("name") or "Unknown Mutation"),
                str(first.get("category") or "physical"),
                is_defect=bool(first.get("is_defect", False)),
                rng=gen,
            )
        return f"The mutagenic calm holds — {explorer} has no pending mutations ready to manifest."
    if key == "survival_day_stasis":
        days = max(1, int(context.get("days") or 1))
        return (
            f"Time glides past the frost-rimmed Stasis Chamber ({days} day(s)): "
            f"{explorer}'s wounds and toxins remain completely frozen."
        )
    if key == "survival_day_tick":
        days = max(1, int(context.get("days") or 1))
        manifested = context.get("manifested_mutations")
        if isinstance(manifested, list) and manifested and isinstance(manifested[0], dict):
            first = manifested[0]
            return narrate_mutation_manifest(
                explorer,
                str(first.get("name") or "Unknown Mutation"),
                str(first.get("category") or "physical"),
                is_defect=bool(first.get("is_defect", False)),
                rng=gen,
            )
        rem = context.get("remaining_pending")
        rem_count = len(rem) if isinstance(rem, list) else 0
        if rem_count > 0:
            return (
                f"{days} wasteland day(s) pass for {explorer}; "
                f"{rem_count} latent mutation(s) continue rewriting flesh beneath the skin."
            )
        return f"{days} wasteland day(s) pass cleanly for {explorer} beneath the 2471 sky."
    return ""
