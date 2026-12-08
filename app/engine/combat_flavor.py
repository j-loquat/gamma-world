"""Prebuilt 1978 Gamma World (2471 AD) combat narration & flavor library.

Pure Python, deterministic/seeded via injectable ``random.Random``.
Provides punchy wasteland prose tailored to weapon kinds, physical and
mental mutations, combat conditions and field effects, creature attack
styles, Force Field barriers, Total Carapace deflection, morale swings,
and combat pack item use.
"""

from __future__ import annotations

import random

WEAPON_KINDS: tuple[str, ...] = (
    "blade",
    "blunt",
    "axe",
    "polearm",
    "bow",
    "laser",
    "blaster",
    "slug",
    "needler",
    "stun",
    "grenade",
    "black_ray",
    "vibro",
    "generic",
)

MONSTER_FLAVOR_KINDS: tuple[str, ...] = (
    "claw",
    "bite",
    "slam",
    "weapon",
    "laser",
    "energy",
    "spit",
    "sting",
    "tentacle",
    "psychic",
    "spore",
    "acid",
    "radiation",
    "generic",
)

PHYSICAL_MUTATION_KINDS: tuple[str, ...] = (
    "electrical",
    "heat",
    "radiation",
    "sonic",
    "quills",
    "gas",
    "light",
    "chameleon",
    "density",
    "generic",
)

CONDITION_EVENT_KINDS: tuple[str, ...] = (
    "stunned_skip",
    "incapacitated_turn",
    "incapacitated_recovered",
    "bleeding_tick",
    "regeneration_tick",
    "absorption_block",
    "leeched_hp_block",
    "physical_reflection",
    "mental_reflection",
    "tear_gas_cloud",
    "mutation_bomb",
)


def _pick(templates: tuple[str, ...], rng: random.Random | None) -> str:
    generator = rng if rng is not None else random.Random()
    return generator.choice(templates)


def classify_weapon_kind(
    weapon_name: str,
    weapon_id: str = "",
    damage_dice: str = "",
) -> str:
    """Classify a weapon into one of the 14 curated flavor categories."""
    text = f"{weapon_name} {weapon_id} {damage_dice}".lower()
    if "black ray" in text or "black-ray" in text or "instant death" in text:
        return "black_ray"
    if "vibro" in text:
        return "vibro"
    if any(k in text for k in ("grenade", "bomb", "missile", "damage pack", "damage-pack", "torc")):
        return "grenade"
    if "laser" in text:
        return "laser"
    if any(k in text for k in ("blaster", "fusion", "plasma")):
        return "blaster"
    if "needler" in text or "needle" in text:
        return "needler"
    if "stun" in text:
        return "stun"
    if any(k in text for k in ("slug", "pistol", "rifle", "gun", "carbine", "shotgun")):
        return "slug"
    if any(k in text for k in ("bow", "crossbow", "sling", "arrow", "bolt")):
        return "bow"
    if "axe" in text or "hatchet" in text:
        return "axe"
    if any(k in text for k in ("spear", "pole", "javelin", "halberd", "glaive", "pike", "lance")):
        return "polearm"
    if any(k in text for k in ("sword", "dagger", "knife", "blade", "machete", "scimitar")):
        return "blade"
    if any(k in text for k in ("club", "mace", "flail", "morning star", "morning-star", "hammer", "staff", "baton")):
        return "blunt"
    return "generic"


def classify_physical_power(mutation_name: str) -> str:
    """Classify a physical mutation into its curated narration category."""
    lowered = mutation_name.strip().lower()
    if "electrical" in lowered:
        return "electrical"
    if "heat" in lowered:
        return "heat"
    if "radiated" in lowered or "radiation" in lowered:
        return "radiation"
    if "sonic" in lowered:
        return "sonic"
    if "quill" in lowered or "spine" in lowered:
        return "quills"
    if "gas" in lowered or "musk" in lowered:
        return "gas"
    if "light" in lowered:
        return "light"
    if "chameleon" in lowered:
        return "chameleon"
    if "density" in lowered:
        return "density"
    return "generic"


def classify_mental_power(mutation_name: str) -> str:
    """Classify a mental mutation into its curated narration category."""
    lowered = mutation_name.strip().lower()
    if "mental blast" in lowered:
        return "mental_blast"
    if "death field" in lowered:
        return "death_field"
    if "life leech" in lowered:
        return "life_leech"
    if "force field" in lowered:
        return "force_field"
    if "repulsion field" in lowered:
        return "repulsion_field"
    if "cryokinesis" in lowered:
        return "cryokinesis"
    if "pyrokinesis" in lowered:
        return "pyrokinesis"
    if "molecular disruption" in lowered:
        return "molecular_disruption"
    if "absorption" in lowered:
        return "absorption"
    if "total healing" in lowered:
        return "total_healing"
    if "mental control over physical state" in lowered or (
        "mental control" in lowered and "physical state" in lowered
    ):
        return "mental_physical_state"
    if "mental control" in lowered:
        return "mental_control"
    if "will force" in lowered:
        return "will_force"
    if "telekinesis" in lowered or "telekinetic arm" in lowered:
        return "telekinesis"
    if "illusion" in lowered:
        return "illusion"
    if "light wave" in lowered:
        return "light_wave"
    if "teleportation" in lowered:
        return "teleportation"
    if "anti-reflection" in lowered or "anti reflection" in lowered or "backfire" in lowered:
        return "backfire"
    return "utility"


# ---------------------------------------------------------------------------
# Player Weapon Hit Templates (6-8 distinct variants per weapon kind)
# Placeholders: {attacker}, {weapon}, {target}, {damage}
# ---------------------------------------------------------------------------

PLAYER_WEAPON_HIT_TEMPLATES: dict[str, tuple[str, ...]] = {
    "blade": (
        "{attacker} lunges through the dust and carves a crimson trench across {target} with {weapon}!",
        "Scrap-forged steel flashes in the wasteland glare as {attacker}'s {weapon} bites deep into {target}!",
        "{attacker} pivots inside {target}'s guard and drives {weapon} home in a brutal slashing arc!",
        "With grim precision, {attacker} whips {weapon} across {target}'s flank, drawing a spray of dark ichor!",
        "{attacker} feints low and rips upward with {weapon}, opening a jagged wound across {target}!",
        "{weapon} whistles through the dry air and slices cleanly into {target}'s exposed ribs!",
        "{attacker} steps in hard and buries the keen edge of {weapon} straight into {target}!",
    ),
    "blunt": (
        "{attacker} brings {weapon} crashing down onto {target} with a bone-jarring crack!",
        "A heavy overhead swing from {attacker}'s {weapon} staggers {target} in a cloud of grit!",
        "{attacker} puts full shoulder weight behind {weapon}, slamming {target} backward with a sickening thud!",
        "{weapon} connects solidly against {target}'s frame, rattling bone and battered hide alike!",
        "{attacker} whips {weapon} in a crushing backhand blow that leaves {target} reeling!",
        "With brutal momentum, {attacker} hammers {target} squarely in the torso with {weapon}!",
        "{attacker}'s {weapon} arcs through the ash-choked air and smashes fiercely into {target}!",
    ),
    "axe": (
        "{attacker} heaves {weapon} in a ferocious arc and cleaves deep into {target}!",
        "The heavy bit of {attacker}'s {weapon} hacks straight through {target}'s guard with raw force!",
        "{attacker} plants both boots in the rubble and chops mercilessly into {target} with {weapon}!",
        "A brutal downward stroke from {weapon} splits hide and muscle across {target}'s shoulder!",
        "{attacker} whirls {weapon} in a punishing horizontal sweep that gouges deep into {target}!",
        "{weapon} bites with ferocious weight, staggering {target} under a wicked wasteland chop!",
        "{attacker} drives the bearded edge of {weapon} hard into {target}, spraying dust and blood!",
    ),
    "polearm": (
        "{attacker} snaps {weapon} forward from reach and impales {target} before it can close!",
        "The long haft of {weapon} blurs as {attacker} drives its steel head deep into {target}!",
        "{attacker} braces {weapon} against the charge and skewers {target} with punishing leverage!",
        "Keeping deadly distance, {attacker} lashes out with {weapon} and tears a deep gash in {target}!",
        "{attacker} thrusts {weapon} past {target}'s defenses in a lightning-fast two-handed strike!",
        "A sweeping thrust from {attacker}'s {weapon} punches cleanly into {target}'s flank!",
        "{attacker} lunges at full extension, driving the barbed tip of {weapon} straight through {target}'s guard!",
    ),
    "bow": (
        "{attacker}'s string snaps taut and sends a shaft from {weapon} thudding deep into {target}!",
        "Fletching blurs across the ruin as {attacker} pins {target} with a dead-center shot from {weapon}!",
        "{attacker} leads {target}'s stride and releases—the missile from {weapon} punches home cleanly!",
        "With steady wasteland aim, {attacker} looses from {weapon} and buries a shot into {target}'s chest!",
        "A sharp twang cuts the silence as {attacker}'s {weapon} plants a vicious hit right into {target}!",
        "{attacker} exhales, releases, and watches a missile from {weapon} rip squarely into {target}!",
        "Arcing over shattered concrete, {attacker}'s shot from {weapon} strikes {target} true!",
    ),
    "laser": (
        "{attacker}'s {weapon} snaps with a blinding ruby beam that sears straight into {target}!",
        "Ozone crackles across the ruins as {attacker} rakes a razor-thin bolt from {weapon} across {target}!",
        "A flash of coherent Ancient light erupts from {weapon}, blistering a smoking trench across {target}!",
        "{attacker} squeezes the emitter stud—{weapon} lances {target} in a hiss of vaporized hide!",
        "The whine of Ancient capacitors peaks as {weapon} drills a glowing wound straight through {target}!",
        "{attacker} tracks {target} cleanly and triggers {weapon}, scorching flesh with a needle of crimson fire!",
        "A searing ruby flash from {attacker}'s {weapon} tags {target} dead center in a plume of acrid smoke!",
    ),
    "blaster": (
        "{attacker}'s {weapon} bellows with Ancient fury, slamming a roaring bolt of plasma into {target}!",
        "Superheated blue-white fire tears out of {weapon} and blasts a smoking crater into {target}!",
        "{attacker} unleashes a howling energy discharge from {weapon} that sends {target} staggering back!",
        "The ruins flash blindingly bright as {weapon} hammers {target} with raw thermic shock!",
        "{attacker} levels {weapon} and fires—an incandescent lance of destruction rips into {target}!",
        "Sparks and scorched dust erupt around {target} as {attacker}'s {weapon} scores a punishing energy hit!",
        "{weapon} kicks hard against {attacker}'s grip, blasting {target} with an unforgiving torrent of energy!",
    ),
    "slug": (
        "{attacker}'s {weapon} barks thunderously across the ruins, punching lead straight into {target}!",
        "Muzzle flash flares in the gloom as {attacker} puts a screaming metallic burst from {weapon} into {target}!",
        "Hot brass clatters onto rubble as {attacker}'s {weapon} tears jagged holes into {target}!",
        "{attacker} squeezes off a tight burst from {weapon}, staggering {target} under high-velocity impact!",
        "A sharp gunshot echoes off crumbling walls as {weapon} drives a slug deep into {target}!",
        "{attacker} sights down {weapon} and fires—{target} jerks violently as the round punches home!",
        "Cordite smoke curls from {weapon} after {attacker} drills a solid ballistic hit into {target}!",
    ),
    "needler": (
        "{attacker}'s {weapon} hisses with a compressed burst, peppering {target} in razor-fine alloy flechettes!",
        "A whisper-quiet burst from {weapon} stitches a deadly line of micro-darts across {target}!",
        "{attacker} fans {weapon} across {target}, driving a swarm of shimmering needles deep under its hide!",
        "With a sharp pneumatic snap, {weapon} shreds {target}'s flank with high-velocity darts!",
        "{attacker} triggers {weapon}—a silent silver cloud of flechettes tears viciously into {target}!",
        "Micro-darts from {attacker}'s {weapon} hiss through the air and lace {target} in pinpoint wounds!",
        "{attacker} zeroes in with {weapon}, unloading a stinging hail of Ancient needles into {target}!",
    ),
    "stun": (
        "{attacker}'s {weapon} emits a rippling cerulean pulse that jolts {target}'s nervous system!",
        "Crackling neural arcs leap from {weapon}, locking {target}'s limbs in violent spasms!",
        "A hum of Ancient shock-wave energy pours from {weapon} and washes squarely over {target}!",
        "{attacker} tags {target} with {weapon}, sending blue static snapping across its convulsing frame!",
        "{weapon} discharges a dazzling stun wave that hammers {target}'s synapses into disarray!",
        "{attacker} fires {weapon}—a pale ring of neural disruption slams right into {target}!",
        "Sparks dance over {target} as {attacker}'s {weapon} delivers a jarring Ancient shock!",
    ),
    "grenade": (
        "{attacker} pulls the pin and hurls {weapon}—it detonates right beside {target} in a roaring hail of shrapnel!",
        "{weapon} arcs cleanly through the ash and erupts at {target}'s feet with a thunderous shockwave!",
        "A deafening Ancient blast rips through the rubble as {attacker}'s {weapon} engulfs {target} in fire and debris!",
        "{attacker} lobs {weapon} dead-on—concussive thunder and jagged fragments tear brutally into {target}!",
        "Smoke, flame, and screaming metal erupt around {target} as {attacker}'s {weapon} blows wide open!",
        "{attacker} pitches {weapon} right into {target}'s stride—the detonation lifts rubble and blasts {target} hard!",
        "With a wicked bounce into position, {attacker}'s {weapon} goes off in a blistering wasteland explosion!",
    ),
    "black_ray": (
        "{attacker}'s {weapon} spits a ribbon of absolute darkness—a chilling void beam that swallows light around {target}!",
        "An unnatural ribbon of pitch-black negation leaps from {weapon} and touches {target} with silent dread!",
        "{attacker} triggers {weapon}, unleashing an eerie beam of Ancient anti-life that severs {target}'s vital spark!",
        "The air turns ice-cold as {weapon} fires a jet of pure blackness directly into {target}'s core!",
        "No flash, no thunder—only a terrifying shaft of shadow from {attacker}'s {weapon} piercing {target}!",
        "Forbidden Shadow Years tech hums as {attacker}'s {weapon} paints a dead-black line straight across {target}!",
        "{attacker} aims {weapon} and releases a beam of utter oblivion straight into {target}!",
    ),
    "vibro": (
        "{attacker}'s {weapon} screams at ultrasonic pitch and shears effortlessly into {target}!",
        "The blurred, humming edge of {weapon} slices through {target}'s tough hide like scorched parchment!",
        "High-frequency sparks fly as {attacker} drives {weapon} deep into {target} with terrifying ease!",
        "{attacker} sweeps the whining blade of {weapon} across {target}, leaving a razor-clean ruin in its wake!",
        "Ancient micro-servos shriek as {attacker}'s {weapon} chews straight through {target}'s guard!",
        "{weapon} vibrates into a lethal silver haze as {attacker} carves brutally into {target}!",
        "{attacker} presses {weapon} home—the sonic-honed edge parts flesh and bone without slowing!",
    ),
    "generic": (
        "{attacker} strikes fast with {weapon} and lands a punishing blow on {target}!",
        "{attacker} finds an opening in {target}'s guard and connects solidly with {weapon}!",
        "Through swirling wasteland dust, {attacker} drives {weapon} squarely into {target}!",
        "{attacker} presses the assault, catching {target} flush with a fierce strike from {weapon}!",
        "A decisive blow from {attacker}'s {weapon} hammers {target} back across the rubble!",
        "{attacker} times the lunge cleanly and tags {target} with a solid hit from {weapon}!",
        "{weapon} slams home as {attacker} tears through {target}'s defenses!",
    ),
}

# ---------------------------------------------------------------------------
# Player Weapon Miss Templates (6-8 distinct variants per weapon kind)
# Placeholders: {attacker}, {weapon}, {target}
# ---------------------------------------------------------------------------

PLAYER_WEAPON_MISS_TEMPLATES: dict[str, tuple[str, ...]] = {
    "blade": (
        "{attacker} slashes wide with {weapon}, slicing only dusty air as {target} darts back!",
        "{target} twists aside at the last heartbeat, letting {attacker}'s {weapon} scrape harmlessly past!",
        "{attacker} thrusts hard with {weapon}, but {target} sidesteps cleanly over the rubble!",
        "Sparks fly off cracked concrete as {attacker}'s {weapon} misses {target} by inches!",
        "{attacker} swings {weapon} in a fierce arc, yet {target} ducks beneath the steel!",
        "{weapon} whistles past {target}'s shoulder, failing to find flesh!",
    ),
    "blunt": (
        "{attacker} swings {weapon} with crushing force, only to shatter a chunk of rubble where {target} stood!",
        "{target} scrambles clear as {attacker}'s {weapon} slams futilely into the cracked ground!",
        "The heavy momentum of {weapon} carries {attacker}'s strike wide of {target}!",
        "{attacker} brings {weapon} around in a wild arc, missing {target} in a swirl of ash!",
        "{target} rolls clear of {attacker}'s overhead blow, leaving {weapon} crashing onto bare stone!",
        "{attacker} overcommits with {weapon}, glancing off nothing but thin wasteland air!",
    ),
    "axe": (
        "{attacker} hacks down fiercely with {weapon}, burying the blade in debris as {target} leaps away!",
        "The heavy swing of {weapon} whistles just past {target}'s ribs without biting!",
        "{target} weaves inside the wide arc of {attacker}'s {weapon} and avoids the chop!",
        "{attacker} heaves {weapon} wide, sending chips of ancient ferrocrete flying instead of blood!",
        "{weapon} cleaves empty dust as {target} jerks back out of reach!",
        "{attacker}'s ferocious axe stroke glances wide, failing to catch {target}!",
    ),
    "polearm": (
        "{attacker} thrusts {weapon} forward, but {target} bats the haft aside and slips the point!",
        "{target} darts laterally as {attacker}'s lunge with {weapon} stabs into empty air!",
        "The tip of {weapon} skitters off fallen rebar, just missing {target}!",
        "{attacker} overextends with {weapon}, letting {target} evade the long reach!",
        "{weapon} flashes forward too high, whistling harmlessly above {target}!",
        "{target} drops low under {attacker}'s sweeping {weapon} strike!",
    ),
    "bow": (
        "{attacker}'s shot from {weapon} streaks wide, clattering off ruined masonry past {target}!",
        "A sudden gust of wasteland wind tugs {attacker}'s missile off course, sparing {target}!",
        "{target} lunges sideways just as {weapon} twangs, letting the shaft bury itself in the dirt!",
        "{attacker} looses fast from {weapon}, but the projectile skims inches over {target}!",
        "The missile from {weapon} ricochets wildly off rusted metal beside {target}!",
        "{attacker}'s hurried shot from {weapon} misses its mark in the shifting dust!",
    ),
    "laser": (
        "A crimson beam from {attacker}'s {weapon} scorches a smoking pit into the ruin wall behind {target}!",
        "{attacker} fires {weapon}, but {target} ducks just as the ruby lance flashes overhead!",
        "A burst of coherent light from {weapon} melts glass into the sand inches beside {target}!",
        "{attacker}'s aim drifts in the dust glare—{weapon}'s beam slices harmlessly past {target}!",
        "Ozone stings the air as {weapon} blasts empty rubble where {target} crouched a blink ago!",
        "{target} darts behind scrap cover just as {attacker}'s {weapon} spits crimson fire!",
    ),
    "blaster": (
        "A thunderous energy bolt from {attacker}'s {weapon} blows a ruined pillar to dust behind {target}!",
        "{attacker} unleashes {weapon}, but the roaring plasma blast passes wide of {target}!",
        "Scorching blue fire from {weapon} vaporizes gravel inches from {target}'s feet!",
        "Heavy recoil pulls {attacker}'s {weapon} high, sending a blinding bolt into the overcast sky!",
        "{target} scrambles clear as {attacker}'s {weapon} turns a chunk of rubble to slag!",
        "An incandescent discharge from {weapon} shrieks past {target} without connecting!",
    ),
    "slug": (
        "{attacker}'s {weapon} barks loudly, kicking up geysers of dust just wide of {target}!",
        "Ricochets whine off ancient steel as {attacker}'s burst from {weapon} misses {target}!",
        "{target} weaves through the rubble while bullets from {weapon} chew up the ground behind it!",
        "{attacker} squeezes off a hurried round from {weapon} that cracks harmlessly past {target}!",
        "Muzzle smoke drifts as {weapon} sprays lead wide of the darting {target}!",
        "The sharp crack of {weapon} echoes across the ruins, but {target} stays untouched!",
    ),
    "needler": (
        "A hiss of micro-darts from {attacker}'s {weapon} pings harmlessly off rusted metal beside {target}!",
        "{attacker} sprays {weapon} wide, scattering shimmering flechettes into the dust behind {target}!",
        "{target} twists away as the silent needle burst from {weapon} slices empty air!",
        "Compressed gas snaps from {weapon}, yet {target} darts just clear of the flechette cloud!",
        "{attacker}'s hurried burst from {weapon} stitches a neat row of holes in the rubble instead of {target}!",
        "Silver darts from {weapon} whisper past {target}'s flank without drawing blood!",
    ),
    "stun": (
        "The cerulean shock pulse from {attacker}'s {weapon} dissipates harmlessly past {target}!",
        "{target} leaps clear as {weapon} sends a crackling stun ring snapping through empty dust!",
        "{attacker} fires {weapon} too late, letting {target} slip outside the neural cone!",
        "Blue static flares off nearby scrap as {attacker}'s {weapon} misses {target} cleanly!",
        "The humming discharge from {weapon} fizzles against ruined masonry behind {target}!",
        "{attacker}'s stun beam skims wide, leaving {target} unshaken!",
    ),
    "grenade": (
        "{attacker} hurls {weapon} long—it explodes in a plume of ash well clear of {target}!",
        "{weapon} takes a wicked bounce off broken concrete and blasts harmlessly behind {target}!",
        "{target} dives behind rubble just before {attacker}'s {weapon} detonates in a roar of debris!",
        "{attacker}'s throw sails wide, letting {weapon} crater empty wasteland dirt beside {target}!",
        "Shrapnel whistles overhead as {weapon} goes off short of {target}'s position!",
        "{weapon} detonates in a billowing cloud of grit, but {target} scrambles clear of the blast!",
    ),
    "black_ray": (
        "A chilling ribbon of blackness from {attacker}'s {weapon} carves silent oblivion through empty air behind {target}!",
        "{target} flinches aside in sheer survival instinct as the void beam of {weapon} misses by a hair!",
        "The lightless shaft from {weapon} passes wide of {target}, leaving a frost-cold silence in its wake!",
        "{attacker}'s aim jerks—the terrifying ray from {weapon} slices only drifting wasteland ash!",
        "Darkness flashes and vanishes as {attacker}'s {weapon} fails to touch {target}!",
        "{target} drops flat beneath the silent black beam from {attacker}'s {weapon}!",
    ),
    "vibro": (
        "{attacker}'s humming {weapon} shears through rusted rebar instead of {target}!",
        "The ultrasonic shriek of {weapon} slices empty dust as {target} darts backward!",
        "{target} narrowly evades the blurred edge of {attacker}'s {weapon}!",
        "{attacker} slashes hard with {weapon}, leaving only a glowing score in stone behind {target}!",
        "Ancient micro-servos whine in frustration as {weapon} misses {target} cleanly!",
        "{attacker}'s sweeping stroke with {weapon} cuts nothing but dry wasteland wind!",
    ),
    "generic": (
        "{attacker} swings {weapon} wide as {target} slips out of reach!",
        "{target} dodges sharply, leaving {attacker}'s strike with {weapon} biting empty air!",
        "{attacker}'s attack with {weapon} glances off wasteland rubble instead of {target}!",
        "Timing slips by a heartbeat—{attacker}'s blow with {weapon} fails to connect with {target}!",
        "{target} scrambles aside just as {attacker} commits with {weapon}!",
        "{attacker} strikes fiercely with {weapon}, but {target} evades the blow!",
    ),
}

PLAYER_WEAPON_HEAVY_TEMPLATES: tuple[str, ...] = (
    "DEVASTATING STRIKE! {attacker} unleashes {weapon} with terrifying force, ripping {damage} damage straight through {target}!",
    "BRUTAL IMPACT! {attacker}'s {weapon} tears into {target} in a shattering wasteland blow ({damage} damage)!",
    "SAVAGE HIT! {target} howls and buckles under a ruinous blast from {attacker}'s {weapon}!",
    "CATACLYSMIC BLOW! {attacker} catches {target} dead-center with {weapon}, inflicting horrific trauma!",
    "CRUSHING SHOT! {attacker} drives {weapon} right through {target}'s vitals—ash and ichor erupt on impact!",
    "LETHAL PRECISION! {attacker}'s {weapon} lands with bone-shattering fury, leaving {target} gravely mangled!",
    "MASSIVE TRAUMA! {attacker} pours everything into {weapon} and hammers {target} with overwhelming devastation!",
)

PLAYER_WEAPON_KILL_TEMPLATES: tuple[str, ...] = (
    "KILLING BLOW! {attacker} finishes {target} with {weapon}—it crashes lifeless into the irradiated dust!",
    "{attacker}'s {weapon} delivers the final stroke, dropping {target} dead among the broken ruins!",
    "DOWN FOR GOOD! {attacker} cuts {target} down with {weapon}; the beast twitches once and goes still!",
    "{target} crumples into the rubble as {attacker}'s {weapon} puts a permanent end to its rampage!",
    "WASTELAND JUSTICE! {attacker}'s decisive hit with {weapon} snuffs the fight out of {target} forever!",
    "{attacker} drives {weapon} home for the kill—{target} collapses in a heap of smoking ruins!",
    "FINISHED! {target} topples lifeless beneath {attacker}'s ruthless strike with {weapon}!",
)

PLAYER_WEAPON_INSTANT_DEATH_TEMPLATES: tuple[str, ...] = (
    "TOTAL ANNIHILATION! The dread ray of {attacker}'s {weapon} touches {target}—and every spark of life blinks out instantly!",
    "SILENT OBLIVION! {attacker}'s {weapon} severs {target}'s vital force in a heartbeat; it collapses dead on the spot!",
    "FORBIDDEN TECH CLAIMS ITS PREY! {target} drops instantaneously beneath the fatal beam of {attacker}'s {weapon}!",
    "ONE TOUCH OF SHADOW! {attacker}'s {weapon} erases {target} in an instant—nothing remains of its fury!",
    "ANCIENT DOOM! {weapon} delivers instant death to {target}, dropping it lifeless without a sound!",
    "BLACKENED SILENCE! {attacker} triggers {weapon} and {target} simply ceases to live, folding straight into the ash!",
    "ABSOLUTE TERMINATION! {attacker}'s {weapon} strikes true—{target} dies instantly under the Shadow Years terror!",
)

PLAYER_WEAPON_SPECIAL_TEMPLATES: tuple[str, ...] = (
    "{attacker} tags {target} squarely with {weapon}, triggering its strange Ancient payload!",
    "{attacker}'s {weapon} lands cleanly on {target}, unleashing bizarre pre-Cataclysm effects!",
    "A direct hit from {attacker}'s {weapon} bathes {target} in unstable Ancient energy!",
    "{attacker} connects dead-on with {weapon}, forcing {target} to endure its exotic effect!",
    "{weapon} strikes home—{attacker} watches Ancient circuitry work its eerie will on {target}!",
    "{attacker} lands {weapon} squarely on {target}, activating its specialized payload!",
)

PLAYER_WEAPON_FATIGUE_TEMPLATES: tuple[str, ...] = (
    "{attacker}'s arms burn like lead—too exhausted to heave {weapon} effectively this round!",
    "Sweat stings {attacker}'s eyes as brutal melee fatigue drags {weapon} down too slowly to strike!",
    "Lungs heaving in the arid wasteland air, {attacker} cannot muster the leverage to swing {weapon}!",
    "Every muscle screams in protest; {attacker} falters under crushing fatigue with {weapon}!",
    "The weight of {weapon} finally catches up—{attacker} staggers, too winded to land an attack!",
    "Exhaustion locks {attacker}'s shoulders, spoiling any chance to strike with {weapon} this turn!",
)

PLAYER_WEAPON_AMMO_EMPTY_TEMPLATES: tuple[str, ...] = (
    "*CLICK!* {attacker}'s {weapon} runs dry—not a single charge or round left in the chamber!",
    "{attacker} squeezes the trigger of {weapon}, only to hear the hollow click of a depleted cell!",
    "Warning lights blink dead on {weapon}—{attacker} is completely out of ammunition!",
    "Empty! {attacker}'s {weapon} coughs nothing but dust and a spent indicator!",
    "{attacker} reaches to fire {weapon}, realizing too late that its magazine is completely dry!",
    "The power gauge on {weapon} reads zero—{attacker} must switch gear or reload!",
)

PLAYER_WEAPON_IMMUNE_TEMPLATES: tuple[str, ...] = (
    "NO EFFECT! {target} shrugs off {attacker}'s {weapon} completely—its mutated physiology is immune to {immune_tag}!",
    "{attacker}'s {weapon} washes harmlessly across {target}, negated by total {immune_tag} immunity!",
    "WASTED SHOT! {target} barely flinches as {weapon} fails against its natural immunity to {immune_tag}!",
    "{weapon} impacts {target} squarely, yet {target}'s {immune_tag} immunity turns the strike into nothing!",
    "Sparks and energy scatter uselessly off {target}—it is utterly impervious to {immune_tag} from {weapon}!",
    "{attacker} scores a clean touch with {weapon}, only to realize {target} cannot be harmed by {immune_tag}!",
)

# ---------------------------------------------------------------------------
# Player Mental Power Templates (6-8 distinct variants per category)
# Placeholders: {attacker}, {power}, {target}, {damage}, {barrier_hp}
# ---------------------------------------------------------------------------

PLAYER_MENTAL_TEMPLATES: dict[str, tuple[str, ...]] = {
    "mental_blast": (
        "{attacker} focuses a searing psychic lance—{power} slams straight into {target}'s skull!",
        "Invisible thunder cracks inside {target}'s mind as {attacker} unleashes a blistering {power}!",
        "Veins stand out at {attacker}'s temples as {power} hammers {target}'s neural core with raw agony!",
        "{attacker}'s eyes flare with mutant focus, blasting {target} backward beneath a jagged {power}!",
        "A screaming wave of pure psionic static tears from {attacker} into {target}'s reeling brain!",
        "{target} staggers and clutches its head as {attacker}'s {power} scrambles its thoughts in crimson pain!",
        "Through the haze of the ruins, {attacker} drives a razor-sharp spike of {power} straight into {target}!",
    ),
    "death_field": (
        "{attacker} opens the dreadful {power}—a wave of necrotic silence drains {target} to the very brink of death!",
        "Shadows stretch unnaturally as {attacker}'s {power} rips the vital spark out of {target}, leaving it barely clinging to life!",
        "A terrifying vacuum of life-energy blooms around {attacker}; {target} collapses gasping at death's edge!",
        "{attacker} pays a heavy toll to unleash {power}, sapping {target} down to its last ragged heartbeat!",
        "Every living cell in range shudders as {attacker}'s {power} bleeds {target} dry to a whisper of life!",
        "An eerie hush falls over the battlefield as {attacker}'s {power} strips away nearly all of {target}'s vitality!",
    ),
    "life_leech": (
        "{attacker} extends a spectral psychic tether—{power} siphons warm vitality straight out of {target}!",
        "{target} shudders as {attacker}'s {power} drinks its life essence across the wasteland air!",
        "Pale wisps of stolen energy surge into {attacker} while {power} drains {target} of strength!",
        "{attacker} locks onto {target}'s pulse and tears 6 points of living vigor loose via {power}!",
        "A sudden chill grips {target} as {attacker}'s {power} leeches fresh vitality directly from its veins!",
        "{attacker} draws breath deeper while {target} weakens under the parasitic pull of {power}!",
    ),
    "force_field": (
        "Air ripples like heat haze as {attacker} raises a shimmering {power} wall ({barrier_hp} HP barrier)!",
        "A translucent dome of humming psionic energy snaps into place around {attacker} ({barrier_hp} HP barrier)!",
        "{attacker} weaves a crackling curtain of solid mental force, ready to absorb {barrier_hp} HP of punishment!",
        "Dust rebounds off an invisible wall as {attacker}'s {power} fortifies the air with {barrier_hp} HP of protection!",
        "With sharp concentration, {attacker} projects a glistening {power} barrier ({barrier_hp} HP) against physical blows!",
        "A prismatic psionic shell locks around {attacker}, shielding them behind {barrier_hp} HP of pure force!",
    ),
    "cryokinesis": (
        "Rime frost spiderwebs across {target}'s hide as {attacker}'s {power} flash-freezes the wasteland air!",
        "{attacker} draws the heat out of the ruins—{power} bites into {target} with crystalline, bone-numbing cold!",
        "Hoarfrost erupts over {target} in a sharp crackle as {attacker} channels {power}!",
        "Breath turns to white mist while {attacker}'s {power} chills {target} to the marrow!",
        "Jagged needles of unnatural winter bloom across {target} under {attacker}'s relentless {power}!",
        "{target} shivers violently as {attacker}'s {power} leeches every shred of warmth from its body!",
    ),
    "pyrokinesis": (
        "Spontaneous flames lick across {target}'s hide as {attacker} ignites the air with {power}!",
        "{attacker}'s stare kindles a roaring flare of {power}, blistering {target} in searing mutant fire!",
        "Heat shimmer explodes into bright orange flame around {target} under {attacker}'s {power}!",
        "The smell of singed hide fills the ruins as {attacker}'s {power} scorches {target}!",
        "{attacker} stokes the ambient thermal energy—{power} erupts across {target} in a crackling blaze!",
        "Flames bloom from nowhere across {target}'s frame as {attacker} drives {power} deeper!",
    ),
    "molecular_disruption": (
        "Reality shudders as {attacker} unleashes {power}—atomic bonds inside {target} rip apart in a blinding flash of ash!",
        "{attacker} burns nearly every drop of vitality to trigger {power}, unraveling {target}'s matter into swirling dust!",
        "A pale, terrifying distortion swallows {target} as {attacker}'s {power} shatters its molecular cohesion!",
        "With staggering psychic strain, {attacker} focuses {power}—chunks of {target} dissolve into gray subatomic mist!",
        "The air snaps like thunder when {attacker}'s {power} unmakes {target} from the inside out!",
        "{attacker} channels forbidden mutant entropy through {power}, tearing {target}'s physical frame to ruin!",
    ),
    "absorption": (
        "A shimmering amber aura coils around {attacker} as {power} attunes their cells to drink in incoming energy!",
        "{attacker} centers their mind and raises {power}, fortifying their frame behind a hungry kinetic buffer!",
        "Faint harmonic static hums across {attacker}'s skin while {power} primes a deep reservoir of protective absorption!",
        "Air bends subtly over {attacker}'s shoulders as {power} locks in, ready to swallow punishing blasts!",
        "{attacker} braces behind a translucent shell of {power}, turning mutated flesh into a living energy sink!",
        "With grim focus, {attacker} awakens {power}, weaving a resilient buffer against the wasteland's worst hazards!",
    ),
    "total_healing": (
        "Warm golden luminescence sweeps through {attacker}'s veins as {power} knits torn flesh and shattered bone back to full strength!",
        "{attacker} draws a deep, steady breath—{power} surges through every cell, erasing every wound in seconds!",
        "Bloodied scars seal shut before the enemy's eyes as {attacker}'s {power} restores full wasteland vitality!",
        "A wave of psionic vigor floods {attacker}'s body, {power} mending lacerations, burns, and bruises completely!",
        "{attacker} locks inward for a heartbeat—{power} surges from marrow to skin, leaving them whole and battle-ready!",
        "Miraculous mutant biology answers {attacker}'s command as {power} banishes every trace of combat trauma!",
    ),
    "mental_physical_state": (
        "{attacker} silences every pain nerve with {power}—sinew swells and wasteland reflexes surge to double speed and might!",
        "Adrenaline and sheer mutant will ignite as {attacker} activates {power}, overriding fatigue to double strength and dexterity!",
        "Eyes blazing with eerie calm, {attacker} masters their own physiology through {power}, moving with blinding lethal power!",
        "{attacker} bends flesh to pure mind via {power}—muscles lock like coiled steel, twice as strong and twice as fast!",
        "Blood loss and exhaustion mean nothing as {attacker}'s {power} pushes their body into superhuman overdrive!",
        "A sharp tremor ripples across {attacker}'s frame—{power} unlocks terrifying bursts of doubled strength and agility!",
    ),
    "will_force": (
        "Iron focus snaps into place—{attacker} channels {power}, charging their next strike with overwhelming mutant intensity!",
        "Static prickles in the dry air as {attacker} summons {power}, doubling down with fierce wasteland resolve!",
        "{attacker}'s gaze hardens to flint—{power} surges through mind and limb, priming a devastating follow-up!",
        "Every stray thought burns away as {attacker} concentrates {power}, supercharging their combat precision!",
        "A quiet hum of raw determination radiates from {attacker} while {power} amplifies their upcoming assault!",
        "{attacker} locks onto the fight with unbreakable grit, letting {power} double the fury of their next blow!",
    ),
    "telekinesis": (
        "Shattered ferrocrete rips off the ruins under {attacker}'s {power} and slams squarely into {target}!",
        "An unseen giant's grip seizes {target} as {attacker} lashes out with crushing {power}!",
        "Rusted rebar and broken masonry whirl through the dust—{attacker} hurls a lethal barrage at {target} via {power}!",
        "{attacker} gestures sharply—a spectral surge of {power} batters {target} backward across the rubble!",
        "Air groans under invisible weight as {attacker}'s {power} hammers {target} with relentless kinetic force!",
        "{target} scrambles wildly for footing while {attacker}'s {power} wrenches and slams it into ruined concrete!",
    ),
    "illusion": (
        "Phantom wasteland nightmares bloom inside {target}'s skull as {attacker} weaves a vivid {power}!",
        "{attacker} projects shimmering mirages and roaring decoys via {power}, leaving {target} snapping at empty shadows!",
        "Sights, snarls, and acrid smells twist through {target}'s senses under {attacker}'s bewildering {power}!",
        "{target} recoils in confusion, flailing at spectral attackers conjured by {attacker}'s {power}!",
        "Reality fractures across the rubble—{attacker}'s {power} wraps {target} in disorienting sensory ghosts!",
        "With wicked mental craft, {attacker} floods {target}'s mind with {power}, throwing its combat instincts into chaos!",
    ),
    "mental_control": (
        "{attacker}'s consciousness crashes into {target}'s mind—{power} seizes its nervous system in an iron psychic grip!",
        "{target}'s eyes glaze over as {attacker} overrides its feral instincts with commanding {power}!",
        "An invisible leash snaps taut across the ruins—{attacker} hijacks {target}'s will through {power}!",
        "{target} freezes mid-stride, its muscles answering {attacker}'s silent orders under {power}!",
        "Psionic dominance surges from {attacker}—{power} bends {target} into an unwilling puppet!",
        "{attacker} threads past {target}'s mental guard and locks down its motor cortex with {power}!",
    ),
    "repulsion_field": (
        "A concussive wall of shimmering force erupts from {attacker}'s {power}, hurling {target} back across the dust!",
        "Air buckles in a roaring ring—{attacker} projects {power}, slamming an invisible barrier against {target}'s charge!",
        "{target} skids backward through the rubble as {attacker}'s {power} shoves the foe out of striking range!",
        "Prismatic distortion snaps between combatants—{attacker}'s {power} pens {target} behind a wall of solid force!",
        "With a sharp sweep of thought, {attacker} raises {power}, blasting {target} off balance in a spray of gravel!",
        "Humming psionic pressure surges outward as {attacker}'s {power} drives {target} back from the line!",
    ),
    "light_wave": (
        "Wasteland daylight bends smoothly around {attacker}'s frame—{power} erases them into ghostly invisibility!",
        "A ripple of refracted glare washes over {attacker} as {power} turns them into nothing but empty air and drifting ash!",
        "{attacker} warps every photon in reach through {power}, vanishing from sight and disrupting laser targeting!",
        "Shadows fold and daylight curves away—{attacker}'s {power} hides them inside a shimmering optical void!",
        "One blink and {attacker} is gone—{power} twists ambient radiation into a flawless cloak of invisibility!",
        "{attacker} shifts the light spectrum with {power}, slipping unseen across the ruined battlefield!",
    ),
    "teleportation": (
        "A sharp thunderclap of displaced air rings out—{attacker} triggers {power} and blinks clear out of harm's way!",
        "Dust swirls into an empty silhouette as {attacker} uses {power}, reappearing yards away across the ruins!",
        "{attacker} folds wasteland distance in a heartbeat—{power} snaps them instantaneously out of the kill zone!",
        "A faint violet shimmer flashes where {attacker} stood—{power} warps them safely to fresh cover!",
        "Air rushes inward with a hollow pop as {attacker} vanishes via {power}, leaving foes striking empty gravel!",
        "{attacker} locks onto a clear patch of rubble and blinks away in a dizzying surge of {power}!",
    ),
    "backfire": (
        "ANTI-REFLECTION BACKFIRE! {attacker}'s treacherous defect reverses {power} straight back into their own skull!",
        "PSYCHIC REBOUND! Mutant Anti-Reflection twists {attacker}'s {power} inward, blasting their own nerves in searing static!",
        "CATASTROPHIC REVERSAL! {attacker}'s {power} whips backward through their own mind—the Anti-Reflection defect strikes home!",
        "Crimson agony explodes behind {attacker}'s eyes as Anti-Reflection turns their own {power} ruthlessly against them!",
        "MUTANT BACKLASH! Instead of reaching the foe, {attacker}'s {power} reflects violently onto its caster!",
        "Sparks of psionic feedback sear {attacker}'s temples—Anti-Reflection flips {power} right back onto the user!",
    ),
    "utility": (
        "{attacker}'s mind reaches across the ruins—{power} locks onto {target} cleanly!",
        "A subtle ripple of mutant will washes over {target} as {attacker}'s {power} takes hold!",
        "{attacker} threads a needle of psionic focus, bending {target} under {power}!",
        "Invisible mental currents surge from {attacker}, establishing {power} squarely on {target}!",
        "{target}'s eyes widen for a split second as {attacker}'s {power} pierces its mental guard!",
        "{attacker} channels {power} with crisp discipline, locking its strange mutant effect onto {target}!",
    ),
    "resist": (
        "{target} snarls and shakes off {attacker}'s {power}—its mental defenses hold firm!",
        "{attacker}'s psionic surge with {power} rebounds harmlessly off {target}'s stubborn mind!",
        "Static crackles between them, but {target} resists the full weight of {attacker}'s {power}!",
        "{target} grits through the psychic pressure and throws off {attacker}'s {power}!",
        "{attacker}'s {power} flickers out against {target}'s fierce willpower!",
        "A brief tremor crosses {target}, then vanishes—{attacker}'s {power} fails to break through!",
    ),
    "no_effect": (
        "NO EFFECT! {target}'s iron Mental Strength laughs off {attacker}'s {power} effortlessly!",
        "{attacker}'s {power} shatters like dry glass against {target}'s towering psychic wall!",
        "Utterly futile—{target}'s mind is far too formidable for {attacker}'s {power} to scratch!",
        "{attacker} pushes {power} to the limit, yet {target} doesn't even notice the mental probe!",
        "An impenetrable psionic barrier meets {attacker}'s {power}—completely ineffective!",
        "{target}'s sheer mental dominance blanks out {attacker}'s {power} before it can take root!",
    ),
    "cooldown": (
        "{attacker}'s temples throb—{power} is still recharging and cannot fire on consecutive rounds!",
        "Psychic recoil lingers from the last surge; {attacker} must let {power} recover this round!",
        "{attacker} reaches for {power}, but their neural pathways need another turn to cool!",
        "Still spent from the previous blast, {attacker}'s {power} refuses to spark this round!",
        "A dull ache warns {attacker} off—{power} can only be unleashed every other melee turn!",
        "{attacker} steadies their breath while {power} rebuilds its psionic charge!",
    ),
    "defect": (
        "{power} is a mutant mental defect—it offers {attacker} no offensive weapon here!",
        "{attacker} cannot weaponize {power}; that quirk of mutated biology is a liability, not an attack!",
        "Nothing happens—{power} is a mental affliction rather than a combat power!",
        "{power} twists inside {attacker}'s psyche but cannot be turned against {target}!",
        "{attacker} realizes {power} provides no attack capability in combat!",
        "No psychic assault manifests; {power} is purely a mental defect!",
    ),
    "immune": (
        "PSIONIC IMMUNITY! {attacker}'s {power} slides off {target}'s alien mind without leaving a trace!",
        "{target} is utterly impervious to {immune_tag}—{attacker}'s {power} accomplishes nothing!",
        "Void static answers {attacker}'s probe; {target}'s immunity to {immune_tag} blanks out {power}!",
        "{attacker} unleashes {power}, only to find {target} completely immune to {immune_tag} assaults!",
        "Not even a flicker—{target}'s natural immunity to {immune_tag} renders {power} useless!",
        "{power} crashes against an unyielding wall; {target} cannot be touched by {immune_tag}!",
    ),
}

# ---------------------------------------------------------------------------
# Player Physical Mutation Power Templates (6 distinct variants per category)
# Placeholders: {attacker}, {power}, {target}, {damage}
# ---------------------------------------------------------------------------

PLAYER_PHYSICAL_MUTATION_HIT_TEMPLATES: dict[str, tuple[str, ...]] = {
    "electrical": (
        "Blue-white bio-lightning crackles across {attacker}'s palms—{power} delivers a ferocious eel-like shock straight through {target}!",
        "Ozone snaps across the ruins as {attacker} discharges {power}, sending high-voltage arcs convulsing through {target}'s hide!",
        "{attacker} lunges in and releases {power}—searing bio-electric current jolts {target}'s nerves with violent sparks!",
        "Hair stands on end as {attacker} channels {power}, blasting {target} with a blinding whip of mutant voltage!",
        "Crackling arcs leap off {attacker}'s fingertips as {power} cooks {target} in a jagged surge of living electricity!",
        "{target} twitches and howls under {attacker}'s eel-like {power}, smoking from raw bio-electric shock!",
    ),
    "heat": (
        "Blistering crimson beams lance from {attacker}'s outstretched hands—{power} sears deep across {target}'s flesh!",
        "The wasteland air shimmers violently as {attacker} projects twin jets of {power}, scorching {target} in acrid smoke!",
        "{attacker} thrusts both palms forward—{power} unleashes incandescent hand beams that blister straight into {target}!",
        "Superheated radiance erupts from {attacker}'s grip as {power} burns a smoking trench right through {target}'s guard!",
        "A wave of furnace-hot fury pours from {attacker}'s hands, {power} charring {target}'s hide on impact!",
        "Glowing thermal lances snap out of {attacker}'s palms, hammering {target} with relentless mutant {power}!",
    ),
    "radiation": (
        "{attacker}'s lenses flare sickly blue-green—{power} floods {target} in a scorching blast of hard wasteland fallout!",
        "Invisible fire erupts from {attacker}'s gaze as {power} batters {target}'s cells with raw radioactive intensity!",
        "An eerie isotope shimmer leaps from {attacker}'s eyes—{power} drenches {target} in lethal gamma heat!",
        "{attacker} locks onto {target} and unleashes {power}, bathing the foe in crackling fallout radiation!",
        "A hot metallic tang fills the ruins as {attacker}'s {power} drills straight into {target}'s mutated frame!",
        "Blinding Cherenkov glare flashes from {attacker}'s eyes—{power} cooks {target} in a deadly surge of radiation!",
    ),
    "sonic": (
        "{attacker} lets loose a bone-rattling shriek of {power}—high-frequency shockwaves shatter across {target}!",
        "Dust blasts outward in concentric rings as {attacker}'s {power} hammers {target} with tissue-tearing sound!",
        "Rusted glass shatters across the ruins when {attacker} unleashes {power}, staggering {target} in acoustic agony!",
        "A devastating wall of discordant resonance tears from {attacker}, {power} rattling {target}'s skull and ribs!",
        "The air warps with screaming ultrasonic pressure as {attacker}'s {power} slams brutally into {target}!",
        "{target} reels wildly under {attacker}'s focused {power}, battered by a thunderous wave of mutant sound!",
    ),
    "quills": (
        "{attacker} whips their limbs forward—a whistling storm of razor-sharp {power} pins and shreds {target}!",
        "Barbed spines erupt from {attacker}'s hide in a deadly volley, {power} lacing {target} in jagged crimson punctures!",
        "With a sharp snap of muscle, {attacker} flings a deadly spread of {power} straight into {target}'s flank!",
        "Needle-keen shafts streak across the rubble as {attacker}'s {power} skewers {target} in a brutal mutant hail!",
        "{attacker} unleashes a bristling fan of {power}, driving wicked biological darts deep beneath {target}'s hide!",
        "Bone-hard needles hiss through the wasteland dust—{attacker}'s {power} tears fiercely into {target}!",
    ),
    "gas": (
        "{attacker} vents a thick, choking plume of {power}, engulfing {target} in blinding, noxious mutant musk!",
        "A foul amber cloud erupts from {attacker}'s glands—{power} wraps {target} in coughing, staggering haze!",
        "Bitter chemical stench floods the ruins as {attacker} blasts {target} squarely with a cloud of {power}!",
        "{target} gags and claws at its face while {attacker}'s {power} settles thickly over the battlefield!",
        "With a sharp hiss of mutant glands, {attacker} sprays pungent {power}, choking {target} in stinging vapors!",
        "Wasteland air turns sour in an instant—{attacker}'s billowing {power} overwhelms {target}'s senses!",
    ),
    "light": (
        "Dazzling white glare detonates from {attacker}'s eyes—{power} erupts like an Ancient flashbulb, blinding {target}!",
        "{attacker} unleashes searing high-candlepower beams through {power}, leaving {target} reeling in spots and panic!",
        "Even full wasteland daylight fades beside {attacker}'s {power}—a blistering eye flash scrambles {target}'s vision!",
        "A sudden supernova snap bursts from {attacker}'s lenses, {power} searing {target}'s retinas and shattering its aim!",
        "{target} recoils blindly, pawing at its eyes under the scorching brilliance of {attacker}'s {power}!",
        "Blinding arcs of pure optical fury erupt from {attacker}—{power} leaves {target} staggered and exposed!",
    ),
    "chameleon": (
        "Pigment ripples like liquid ash across {attacker}'s skin—{power} melts their silhouette straight into the wasteland cover!",
        "Within a heartbeat, {attacker}'s body shifts to match cracked concrete and scrub under {power}, vanishing from plain sight!",
        "Mottled grays and rust-reds bloom across {attacker}'s hide as {power} erases their outline against the ruins!",
        "{attacker} freezes beside shattered masonry—{power} renders them almost impossible to pick out from the rubble!",
        "Wasteland camouflage snaps into place seamlessly as {attacker} activates {power}, throwing off enemy targeting!",
        "Color drains and reforms across {attacker}'s frame—{power} blends them cleanly into the shadowed wreckage!",
    ),
    "density": (
        "Atoms pack tight with a deep metallic groan—{attacker} engages {power}, hardening their body into living ferro-alloy!",
        "{attacker}'s silhouette condenses into hyper-dense muscle and bone under {power}, ready to turn blades and claws aside!",
        "Gravel crunches beneath sudden weight as {attacker} triggers {power}, fortifying their molecular structure against impact!",
        "With eerie mutant poise, {attacker} shifts their mass via {power}, turning fragile flesh into anvil-hard armor!",
        "A subtle shudder runs down {attacker}'s frame—{power} compresses their tissues to shrug off brutal wasteland blows!",
        "{attacker} locks their molecular lattice tight through {power}, standing rock-solid against the coming storm!",
    ),
    "generic": (
        "{attacker} channels raw mutant physiology—{power} lashes out cleanly across the ruins into {target}!",
        "Bizarre 2471 biology surges through {attacker}'s frame as {power} catches {target} squarely!",
        "{attacker} unleashes their innate {power}, staggering {target} in a burst of wasteland fury!",
        "Mutated organs flare into action—{attacker} drives {power} straight past {target}'s guard!",
        "With feral wasteland instinct, {attacker} triggers {power} and tags {target} flush!",
        "Strange evolutionary might answers {attacker}'s call as {power} strikes {target} hard!",
    ),
}

PLAYER_PHYSICAL_MUTATION_MISS_TEMPLATES: dict[str, tuple[str, ...]] = {
    "electrical": (
        "Blue bio-arcs crackle wildly off {attacker}'s hands, grounding into rusted scrap inches short of {target}!",
        "{target} jerks back just in time as {attacker}'s eel-like {power} snaps harmlessly through empty dust!",
        "Ozone stings the air, yet {attacker}'s discharge of {power} fails to bridge the gap to {target}!",
        "{attacker} lunges with crackling {power}, but {target} twists clear of the live voltage!",
        "Sparks dance uselessly across broken concrete as {attacker}'s {power} misses {target}!",
        "{target} scrambles out of touch range before {attacker}'s surging {power} can shock home!",
    ),
    "heat": (
        "Twin hand beams from {attacker}'s {power} fuse sand into glass inches wide of the darting {target}!",
        "{target} dives behind ruined ferrocrete just as {attacker}'s blistering {power} sweeps overhead!",
        "Shimmering crimson waves from {attacker}'s {power} scorch empty rubble where {target} stood a heartbeat ago!",
        "{attacker}'s aim drifts in the dust—{power} chars the wall behind {target} without burning flesh!",
        "Heat shimmer ripples past {target}'s flank as {attacker}'s {power} narrowly misses its mark!",
        "{target} rolls clear of the searing hand beams unleashed by {attacker}'s {power}!",
    ),
    "radiation": (
        "A hot blue-green flash from {attacker}'s {power} washes harmlessly past {target} into the ruins!",
        "{target} ducks behind dense wreckage just before {attacker}'s {power} can lock onto it!",
        "Eerie isotope glare from {attacker}'s lenses cuts wide, sparing {target} from fallout burns!",
        "{attacker} blasts {power} across the dust, but {target} slips outside the narrow radiation cone!",
        "Invisible rays from {attacker}'s {power} hiss across bare masonry instead of {target}!",
        "{target} scrambles out of line-of-sight as {attacker}'s scorching {power} dissipates into thin air!",
    ),
    "sonic": (
        "A shattering boom from {attacker}'s {power} kicks up ash, yet {target} braces and shrugs off the shockwave!",
        "High-frequency screeching from {attacker}'s {power} echoes off crumbling walls without rattling {target}!",
        "{target} flattens behind cover as {attacker}'s howling {power} roars harmlessly overhead!",
        "Acoustic ripples scatter across the rubble—{attacker}'s {power} fails to break {target}'s stride!",
        "Dust rains from ruined girders under {attacker}'s {power}, but {target} endures the blast unscathed!",
        "{attacker} unleashes a fierce burst of {power}, yet {target} resists the jarring vibration!",
    ),
    "quills": (
        "A whistling volley of {attacker}'s {power} clatters harmlessly off rusted steel beside {target}!",
        "{target} weaves sideways as {attacker}'s barbed {power} buries itself in shattered masonry!",
        "Sharp needles from {attacker}'s {power} hiss past {target}'s hide without drawing a drop of blood!",
        "{attacker} flings a rapid spread of {power}, but {target} leaps clear of the razor barrage!",
        "Bone-hard spines from {attacker}'s {power} scatter into the wasteland grit short of {target}!",
        "{target} ducks cleanly under {attacker}'s flying volley of {power}!",
    ),
    "gas": (
        "A sudden wasteland gust shreds {attacker}'s cloud of {power}, blowing the noxious musk clear of {target}!",
        "{target} bounds upwind before {attacker}'s choking {power} can settle over its snout!",
        "Foul vapors from {attacker}'s {power} drift harmlessly across empty rubble beside {target}!",
        "{target} snorts fiercely and shakes off the stinging haze of {attacker}'s {power}!",
        "The billowing plume of {attacker}'s {power} disperses too fast in the dry breeze to impair {target}!",
        "{attacker} vents a sharp burst of {power}, yet {target} resists the foul mutant musk!",
    ),
    "light": (
        "{target} averts its eyes at the last instant, escaping the blinding flash of {attacker}'s {power}!",
        "Dazzling glare erupts from {attacker}'s {power}, yet {target} blinks through the brilliance unhindered!",
        "{target} ducks behind jagged scrap just as {attacker}'s {power} explodes in searing white light!",
        "Even the harsh snap of {attacker}'s {power} fails to dazzle the battle-hardened {target}!",
        "Blinding beams from {attacker}'s lenses flare across the ruins, but {target} shields its gaze in time!",
        "{attacker} triggers a fierce optical burst of {power}, only for {target} to shrug off the glare!",
    ),
    "chameleon": (
        "Shifting dust betrays {attacker}'s footstep—{power} fails to fool {target}'s keen predator senses!",
        "{attacker}'s skin ripples with {power}, but moving rubble gives away their position in the haze!",
        "Before {attacker}'s pigment can settle under {power}, stray debris disrupts their camouflage!",
        "{attacker} tries to melt into the wreckage with {power}, yet harsh shadows expose their outline!",
        "Ash clings unevenly to {attacker}'s gear, spoiling the seamless blend of {power} for a moment!",
        "{power} flickers across {attacker}'s hide without fully hiding them from watchful wasteland eyes!",
    ),
    "density": (
        "{attacker} strains to compress their mass with {power}, but combat jolts break their molecular focus!",
        "A brief tremor crosses {attacker}'s frame—{power} fails to lock their molecular structure in time!",
        "{attacker} reaches for the iron resilience of {power}, yet the sudden shift slips away mid-turn!",
        "Molecular cohesion falters for a heartbeat as {attacker}'s {power} refuses to stabilize!",
        "{attacker} tries to harden through {power}, losing balance on loose gravel before the change completes!",
        "The density shift of {power} ripples and fades before {attacker}'s frame can fully solidify!",
    ),
    "generic": (
        "{attacker} unleashes {power}, but {target} darts aside and avoids the mutant surge!",
        "{target} resists the brunt of {attacker}'s {power}, pressing forward through the dust!",
        "{attacker}'s sudden burst of {power} goes wide across the ruined wasteland floor!",
        "Timing slips by a fraction of a second—{attacker}'s {power} fails to connect with {target}!",
        "{target} scrambles clear just as {attacker} fires off their {power}!",
        "{attacker} triggers {power} fiercely, yet {target} shrugs off the attempt!",
    ),
}

PLAYER_PHYSICAL_MUTATION_COOLDOWN_TEMPLATES: tuple[str, ...] = (
    "{attacker}'s mutated glands still burn from the last surge—{power} needs more time to recharge!",
    "Biological reserves run dry for the moment; {attacker} cannot fire {power} again just yet!",
    "{attacker} reaches for {power}, feeling only exhausted tissue recovering between discharges!",
    "Still spent from its previous blast, {attacker}'s {power} refuses to trigger this melee round!",
    "A sharp biological cramp warns {attacker} off—{power} is still on cooldown!",
    "{attacker} steadies their breathing while their body rebuilds the charge for {power}!",
)

PLAYER_PHYSICAL_MUTATION_IMMUNE_TEMPLATES: tuple[str, ...] = (
    "NO EFFECT! {target} shrugs off {attacker}'s {power}—its mutated biology is utterly immune to {immune_tag}!",
    "{attacker}'s {power} washes harmlessly across {target}, negated by total {immune_tag} immunity!",
    "WASTED SURGE! {target} barely flinches as {power} fails against its natural immunity to {immune_tag}!",
    "{power} strikes {target} cleanly, yet {target}'s {immune_tag} immunity turns the blast into nothing!",
    "Energy scatters uselessly off {target}—it cannot be harmed by {immune_tag} from {power}!",
    "{attacker} lands {power} dead-on, only to realize {target} is completely impervious to {immune_tag}!",
)

# ---------------------------------------------------------------------------
# Monster Attack Hit Templates (6-8 distinct variants per flavor_kind)
# Placeholders: {monster}, {attack}, {target}, {damage}
# ---------------------------------------------------------------------------

MONSTER_HIT_TEMPLATES: dict[str, tuple[str, ...]] = {
    "claw": (
        "{monster} lunges in a savage blur and rakes its {attack} cleanly across {target}!",
        "Razor talons flash—{monster} rips a jagged crimson furrow into {target} with {attack}!",
        "{monster} slashes fiercely with {attack}, tearing through gear and hide alike!",
        "With feral speed, {monster} hooks {attack} deep into {target}'s flank!",
        "{monster} batters past {target}'s guard and scores a vicious gash with {attack}!",
        "Curved wasteland claws shred the dust as {monster}'s {attack} carves brutally into {target}!",
    ),
    "bite": (
        "{monster} snaps forward and clamps its {attack} brutally onto {target}!",
        "Jagged fangs sink home as {monster} worries {target} with a savage {attack}!",
        "{monster} lunges with jaws agape, crushing down on {target} in a ferocious {attack}!",
        "A wet, terrifying snap echoes as {monster}'s {attack} tears deep into {target}!",
        "{monster} darts past {target}'s defense and latches on with a punishing {attack}!",
        "Slavering jaws lock hard—{monster} rips flesh with a wicked {attack}!",
    ),
    "slam": (
        "{monster} barrels forward like collapsing masonry, smashing {target} with a brutal {attack}!",
        "A thunderous {attack} from {monster} lifts {target} off their boots and drives them back!",
        "{monster} throws its massive mutated bulk into {attack}, jolting {target} to the bone!",
        "Dust explodes underfoot as {monster} hammers {target} squarely with a crushing {attack}!",
        "{monster} batters straight through {target}'s guard with a punishing {attack}!",
        "Impact booms across the ruins as {monster}'s {attack} sends {target} staggering!",
    ),
    "weapon": (
        "{monster} swings its {attack} with surprising wasteland skill and catches {target} flush!",
        "A sharp blow from {monster}'s {attack} punches straight past {target}'s guard!",
        "{monster} presses the melee, driving its {attack} hard into {target}!",
        "With grim efficiency, {monster} brings its {attack} crashing into {target}!",
        "{monster} lunges and tags {target} with a vicious strike from its {attack}!",
        "Battle-scarred gear flashes as {monster} lands a punishing hit with {attack}!",
    ),
    "laser": (
        "Blinding ruby light lances from {monster}'s {attack}, searing straight into {target}!",
        "Ozone snaps through the air as {monster} sweeps a scorching {attack} across {target}!",
        "{monster} locks on and fires {attack}—a crimson beam blisters {target} in smoking pain!",
        "A sudden flash of lethal Ancient light from {monster}'s {attack} tags {target} dead center!",
        "Coherent fire erupts from {monster}'s {attack}, burning a ragged trench across {target}!",
        "{monster} tracks {target} cleanly and drills a glowing wound with its {attack}!",
    ),
    "energy": (
        "Crackling mutant energy surges from {monster}'s {attack} and blasts squarely into {target}!",
        "A howling arc of raw power leaps from {monster}'s {attack}, jolting {target} hard!",
        "Sparks shower across the ruins as {monster} slams {target} with a searing {attack}!",
        "{monster} discharges {attack}—an incandescent surge tears straight into {target}!",
        "Blinding static and scorching heat erupt over {target} from {monster}'s {attack}!",
        "{monster} channels fierce wasteland power, hammering {target} with its {attack}!",
    ),
    "spit": (
        "{monster} rears back and hurls a glob of {attack} straight into {target}!",
        "A foul stream of {attack} arcs across the rubble and splatters squarely across {target}!",
        "{monster} hisses and fires {attack} with eerie accuracy, coating {target}!",
        "With a wet snap, {monster} lands a stinging jet of {attack} right on {target}!",
        "{target} flinches too late as {monster}'s {attack} splashes directly across them!",
        "A glistening volley of {attack} whips from {monster} and strikes {target} flush!",
    ),
    "sting": (
        "{monster} whips its barbed appendage forward and drives its {attack} deep into {target}!",
        "A lightning-fast jab from {monster}'s {attack} pierces straight through {target}'s guard!",
        "{monster} arches and strikes—its wicked {attack} punches sharply into {target}!",
        "Cold fire flares where {monster}'s {attack} sinks home into {target}!",
        "{monster} snaps out like a coiled spring, planting its venomous {attack} into {target}!",
        "A razor-tipped {attack} darts from {monster} and impales {target} cleanly!",
    ),
    "tentacle": (
        "A whipping lash of {monster}'s {attack} wraps and slams hard against {target}!",
        "Coiling sinew snaps out of the dust—{monster}'s {attack} lashes brutally across {target}!",
        "{monster} sends its writhing {attack} cracking against {target} like a heavy cable!",
        "Barbed flesh blurs as {monster}'s {attack} ensnares and batters {target}!",
        "{monster} strikes from a wicked angle, whipping {attack} straight into {target}'s ribs!",
        "A thrashing {attack} from {monster} smashes through {target}'s guard with crushing grip!",
    ),
    "psychic": (
        "{monster}'s alien mind lashes out—{attack} slams into {target}'s skull like a red-hot spike!",
        "A piercing shriek of mental static tears from {monster}, staggering {target} under {attack}!",
        "Invisible force hammers {target}'s consciousness as {monster} drives {attack} home!",
        "{monster} fixes an eerie stare on {target} and unleashes a punishing psychic {attack}!",
        "Blood rushes in {target}'s ears as {monster}'s {attack} breaches their mental defenses!",
        "A cold tide of mutant psionics surges from {monster}, racking {target} with {attack}!",
    ),
    "spore": (
        "{monster} bursts with a choking cloud of {attack}, engulfing {target} in alien haze!",
        "A billowing plume of mutated {attack} erupts from {monster} and washes right over {target}!",
        "{monster} shudders and vents thick {attack} straight into {target}'s face!",
        "Drifting golden-green {attack} pours from {monster}, clinging ruthlessly to {target}!",
        "The air turns foul in an instant as {monster}'s {attack} blankets {target}!",
        "{monster} unleashes a sudden volley of noxious {attack} that catches {target} squarely!",
    ),
    "acid": (
        "Hissing droplets of {monster}'s {attack} splash across {target}, eating furiously into gear and flesh!",
        "A corrosive spray of {attack} erupts from {monster}, raising acrid white smoke off {target}!",
        "{monster} unleashes boiling {attack} that blisters straight through {target}'s defenses!",
        "Bitter chemical fumes rise as {monster}'s {attack} burns viciously across {target}!",
        "{monster} drenches {target} in sizzling {attack}, scarring hide and armor alike!",
        "A searing arc of {monster}'s {attack} splashes squarely onto {target} with a wicked hiss!",
    ),
    "radiation": (
        "An eerie blue-green shimmer pulses from {monster}'s {attack}, bathing {target} in deadly fallout!",
        "Invisible fire washes over {target} as {monster} unleashes a scorching {attack}!",
        "Metallic taste floods {target}'s mouth while {monster}'s {attack} floods the ruins with hard rays!",
        "{monster} flares with hot isotope glow, blasting {target} directly with {attack}!",
        "A wave of sickening wasteland heat radiates from {monster}'s {attack} straight through {target}!",
        "Geiger-clicking fury erupts from {monster}, drenching {target} in a lethal {attack}!",
    ),
    "generic": (
        "{monster} lunges through the ruins and strikes {target} cleanly with {attack}!",
        "{monster} presses forward fiercely, catching {target} with a punishing {attack}!",
        "A sudden rush from {monster} breaks {target}'s guard as {attack} connects!",
        "{monster} snarls and lands a hard-hitting {attack} right onto {target}!",
        "Through swirling wasteland grit, {monster}'s {attack} slams squarely into {target}!",
        "{monster} seizes an opening and hammers {target} with a ferocious {attack}!",
    ),
}

# ---------------------------------------------------------------------------
# Monster Attack Miss Templates (6 distinct variants per flavor_kind)
# Placeholders: {monster}, {attack}, {target}
# ---------------------------------------------------------------------------

MONSTER_MISS_TEMPLATES: dict[str, tuple[str, ...]] = {
    "claw": (
        "{monster} swipes wildly with {attack}, slicing only dusty air past {target}!",
        "{target} ducks beneath {monster}'s raking {attack}, hearing talons whistle overhead!",
        "Sparks scratch off ruined steel as {monster}'s {attack} misses {target} narrowly!",
        "{monster} lunges with {attack}, but {target} pivots cleanly out of reach!",
        "{monster}'s wicked claws gouge crumbling concrete instead of {target}!",
        "{target} twists aside just as {monster} slashes down with {attack}!",
    ),
    "bite": (
        "{monster}'s jaws snap shut on empty wasteland air inches from {target}!",
        "{target} shoves back just in time as {monster} lunges with a snapping {attack}!",
        "Teeth clack loudly in the dust—{monster}'s fierce {attack} fails to catch {target}!",
        "{monster} snaps wide with {attack}, tearing only a scrap of drifting rag!",
        "{target} sidesteps {monster}'s slavering lunge, escaping the {attack} unscathed!",
        "{monster} overshoots its {attack}, biting down on nothing but grit!",
    ),
    "slam": (
        "{monster} charges in with {attack}, crashing into broken rubble as {target} vaults clear!",
        "The ground shudders where {target} stood a heartbeat ago—{monster}'s {attack} whiffs!",
        "{target} rolls neatly aside, letting {monster}'s heavy {attack} smash empty debris!",
        "{monster} swings wide with {attack}, carried off balance by its own bulk!",
        "A thunderous {attack} from {monster} pulverizes ancient concrete instead of {target}!",
        "{target} slips around {monster}'s lumbering {attack} without taking a scratch!",
    ),
    "weapon": (
        "{monster} swings its {attack} wide, clanging harmlessly off fallen metal!",
        "{target} parries and steps back as {monster}'s {attack} whistles past!",
        "{monster} thrusts hard with {attack}, but {target} slips cleanly outside the line!",
        "A fierce strike from {monster}'s {attack} cuts nothing but ash-laden air!",
        "{target} ducks under the arc of {monster}'s {attack} without a scratch!",
        "{monster}'s hurried blow with {attack} misses {target} by a handspan!",
    ),
    "laser": (
        "A searing beam from {monster}'s {attack} melts glass into the rubble just past {target}!",
        "{target} throws themselves low as {monster}'s ruby {attack} scorches the air overhead!",
        "Ozone snaps harmlessly behind {target}—{monster}'s {attack} cuts wide!",
        "{monster} fires {attack}, blasting a smoking furrow across the ruins beside {target}!",
        "A blinding flash from {monster}'s {attack} misses {target} by mere inches!",
        "{target} darts behind scrap cover just before {monster}'s {attack} beams past!",
    ),
    "energy": (
        "Crackling power from {monster}'s {attack} grounds out into rusted metal beside {target}!",
        "{target} dives clear as {monster}'s glowing {attack} blasts empty stone behind them!",
        "Blue sparks scatter across the dust—{monster}'s {attack} surges harmlessly wide!",
        "{monster} unleashes {attack}, but the wild discharge streaks past {target}!",
        "A roaring bolt from {monster}'s {attack} scorches the air inches from {target}!",
        "{target} slips aside as {monster}'s energy {attack} fizzles into the rubble!",
    ),
    "spit": (
        "{monster} hurls {attack} across the ruins, splattering harmlessly onto broken stone beside {target}!",
        "{target} jerks aside as {monster}'s glistening {attack} whips past their shoulder!",
        "A foul gob of {attack} from {monster} sizzles in the dirt short of {target}!",
        "{monster} fires {attack} too high, painting the ruined wall behind {target}!",
        "{target} ducks cleanly beneath {monster}'s sudden jet of {attack}!",
        "{monster}'s aim drifts—the {attack} misses {target} completely!",
    ),
    "sting": (
        "{monster}'s barbed {attack} snaps forward, stabbing only empty air beside {target}!",
        "{target} leaps backward just as {monster} whips its lethal {attack} through their guard!",
        "The sharp tip of {monster}'s {attack} skitters harmlessly off ancient scrap!",
        "{monster} strikes fast with {attack}, yet {target} evades the venomous jab!",
        "A whistling lunge from {monster}'s {attack} comes up inches short of {target}!",
        "{target} sidesteps {monster}'s coiled strike, letting the {attack} miss wide!",
    ),
    "tentacle": (
        "{monster}'s thrashing {attack} cracks against rubble where {target} stood a split-second ago!",
        "{target} ducks beneath the sweeping lash of {monster}'s {attack}!",
        "Writhing flesh snaps wide—{monster}'s {attack} fails to snare {target}!",
        "{monster} whips {attack} across the ruins, kicking up dust but missing {target}!",
        "{target} leaps clear over the coiling strike of {monster}'s {attack}!",
        "The whipping reach of {monster}'s {attack} sails harmlessly past {target}!",
    ),
    "psychic": (
        "{target} grits their teeth and throws off {monster}'s intrusive {attack}!",
        "A sharp tremor of psychic static fades—{monster}'s {attack} fails to breach {target}'s mind!",
        "{target}'s mental defenses hold firm against {monster}'s probing {attack}!",
        "{monster}'s eerie {attack} rebounds harmlessly off {target}'s resolute will!",
        "Brief phantom whispers vanish in the wind as {target} resists {monster}'s {attack}!",
        "{monster} pushes {attack} hard, but {target} refuses to yield mentally!",
    ),
    "spore": (
        "A sharp gust scatters {monster}'s drifting {attack} safely away from {target}!",
        "{target} holds their breath and darts clear of {monster}'s choking {attack} cloud!",
        "{monster} vents a haze of {attack}, but {target} stays well upwind of the plume!",
        "Foul spores from {monster}'s {attack} settle harmlessly into the ash beside {target}!",
        "{target} weaves clear before {monster}'s bursting {attack} can settle on them!",
        "{monster}'s noxious {attack} drifts wide in the wasteland breeze!",
    ),
    "acid": (
        "Sizzling droplets from {monster}'s {attack} pit the concrete inches beside {target}!",
        "{target} scrambles back as {monster}'s corrosive {attack} splashes harmlessly onto rubble!",
        "Acrid smoke rises from the dirt where {monster}'s {attack} landed short of {target}!",
        "{monster} sprays {attack} wide, dissolving rusted scrap instead of {target}!",
        "{target} dives sideways, escaping {monster}'s boiling {attack} without a burn!",
        "Hissing chemical spray from {monster}'s {attack} arcs cleanly past {target}!",
    ),
    "radiation": (
        "{target} drops behind dense rubble just as {monster}'s hot {attack} sweeps harmlessly past!",
        "The eerie glow of {monster}'s {attack} washes wide across empty ruins!",
        "{monster} pulses with unstable {attack}, but {target} evades the lethal cone!",
        "A fleeting flash of fallout haze misses {target} as {monster}'s {attack} goes off-line!",
        "{target} scrambles out of line-of-sight before {monster}'s {attack} can lock on!",
        "{monster}'s scorching {attack} dissipates into the wasteland air without tagging {target}!",
    ),
    "generic": (
        "{monster} strikes fiercely with {attack}, but {target} evades the blow!",
        "{target} slips aside in the dust as {monster}'s {attack} misses wide!",
        "{monster} lunges with {attack}, hitting only crumbled wasteland rubble!",
        "A split-second sidestep lets {target} dodge {monster}'s {attack} cleanly!",
        "{monster}'s hurried {attack} whistles past {target} without connecting!",
        "{target} stays just out of reach as {monster}'s {attack} falls short!",
    ),
}

# ---------------------------------------------------------------------------
# Defense & Morale Templates (6-8 distinct variants each)
# ---------------------------------------------------------------------------

MONSTER_CARAPACE_DEFLECT_TEMPLATES: tuple[str, ...] = (
    "CARAPACE DEFLECTS! {monster}'s {attack} scrapes loudly across {target}'s Total Carapace, blunting the blow to {damage} damage!",
    "Chitin plates ring like hammered steel as {target}'s Total Carapace halves {monster}'s {attack} down to {damage} damage!",
    "{monster} lands {attack}, but {target}'s armored Total Carapace turns the worst of it aside ({damage} damage)!",
    "Sparks and dust fly off natural armor—{target}'s Total Carapace absorbs half the impact of {monster}'s {attack}!",
    "A brutal {attack} from {monster} crashes onto {target}'s Total Carapace, reduced to {damage} glancing damage!",
    "{target} braces behind thick chitin; {monster}'s {attack} skids across the Total Carapace for only {damage} damage!",
)

MONSTER_FORCE_FIELD_FULL_TEMPLATES: tuple[str, ...] = (
    "FORCE FIELD HOLDS! {monster}'s {attack} detonates in bright ripples against the shimmering barrier ({absorbed} dmg absorbed, {remaining} HP left)!",
    "PSIONIC WALL! The translucent Force Field flares brilliant gold, soaking all {absorbed} damage from {monster}'s {attack}!",
    "{monster}'s {attack} rebounds off {target}'s humming Force Field in a shower of harmless sparks ({remaining} barrier HP left)!",
    "Energy rings cascade across the barrier as {target}'s Force Field effortlessly swallows {monster}'s {attack}!",
    "SOLID AIR! {monster}'s ferocious {attack} stops dead against the glistening Force Field ({absorbed} absorbed)!",
    "A resonant chime hums through the ruins as {target}'s Force Field drinks up the full impact of {monster}'s {attack}!",
)

MONSTER_FORCE_FIELD_SHATTER_TEMPLATES: tuple[str, ...] = (
    "BARRIER SHATTERED! {monster}'s {attack} breaks through the Force Field ({absorbed} absorbed), spilling {damage} damage onto {target}!",
    "The shimmering Force Field cracks like spun glass under {monster}'s {attack}—{absorbed} absorbed, {damage} bleeds through!",
    "FORCE FIELD COLLAPSES! The energy wall absorbs {absorbed} from {monster}'s {attack} before vanishing, leaving {target} taking {damage}!",
    "Sparks rain down as {monster}'s brutal {attack} overloads the Force Field ({absorbed} soaked, {damage} damage dealt)!",
    "With a sharp psionic snap, the Force Field fails against {monster}'s {attack}—{absorbed} blocked, {damage} hits home!",
    "The barrier flickers out under {monster}'s {attack}, softening the blow by {absorbed} while {damage} still punches through!",
)

MORALE_BREAK_TEMPLATES: tuple[str, ...] = (
    "MORALE BROKEN! Battered and bloodied, the surviving {creature} force panics and scrambles away into the ruins!",
    "ROUT! Realizing the hunt has turned deadly, the remaining {creature} break formation and flee into the wasteland!",
    "THE ENEMY FLEES! Shaken by heavy losses, the {creature} pack abandons the fight and vanishes behind crumbling walls!",
    "VICTORY BY ROUT! The surviving {creature} lose their nerve and bolt frantically into the irradiated brush!",
    "BROKEN SPIRIT! With half their number fallen, the {creature} turn tail and sprint away from the carnage!",
    "RETREAT! The {creature} force shatters in terror, leaving the blood-stained battlefield behind!",
)

MORALE_HOLD_TEMPLATES: tuple[str, ...] = (
    "MORALE HOLDS! Despite heavy losses, the surviving {creature} bare their fury and refuse to give an inch!",
    "UNYIELDING! Bloodied and cornered, the remaining {creature} snarl defiantly and press the attack!",
    "NO RETREAT! The {creature} force steadies its nerve and surges back into the fray!",
    "FIERCE RESOLVE! Even half-decimated, the {creature} hold their ground with wasteland tenacity!",
    "THE FOE STANDS FAST! Rather than flee, the surviving {creature} dig in for a fight to the finish!",
    "IRON NERVE! The {creature} rally amidst the dust and refuse to break!",
)

# ---------------------------------------------------------------------------
# Combat Start Templates (6 variants each)
# ---------------------------------------------------------------------------

COMBAT_START_PLAYER_FIRST_TEMPLATES: tuple[str, ...] = (
    "Out of the ash-choked ruins {verb_emerge} {subject}—{actor_note} you seize the initiative!",
    "Rubble shifts as {subject} {verb_appear} into view, yet your wasteland reflexes put you on the draw first!",
    "Danger erupts ahead: {subject_cap} {verb_close} in, but your swift instincts grant you the opening strike!",
    "A shadow moves through the wreckage—{subject} {verb_lock} onto you, and you beat the foe to the punch!",
    "Battle stations! {subject_cap} {verb_surge} from cover, yet you hold the drop on the opening round!",
    "Dust swirls around {subject}—with steady nerves, you seize first action!",
)

COMBAT_START_MONSTER_FIRST_TEMPLATES: tuple[str, ...] = (
    "AMBUSH! {subject_cap} {verb_burst} out of the ruins and {verb_lunge} before you can react!",
    "No warning—{subject} {verb_surge} from shattered cover and {verb_claim} the opening strike!",
    "Wasteland predators move fast: {subject_cap} {verb_beat} your draw on the opening round!",
    "A sudden snarl splits the silence as {subject} {verb_leap} into the fray ahead of you!",
    "Caught on the back foot! {subject_cap} {verb_rush} forward first through the swirling ash!",
    "Movement erupts from the wreckage—{subject} {verb_seize} initiative and {verb_close} hard!",
)

# ---------------------------------------------------------------------------
# Combat Pack / Usable Inventory Templates (6 variants per action)
# Placeholders: {actor}, {item}, {target}, {healed}
# ---------------------------------------------------------------------------

INVENTORY_USE_TEMPLATES: dict[str, tuple[str, ...]] = {
    "throwable": (
        "{actor} rips {item} from their combat pack, arms it, and hurls it straight at {target}!",
        "Reaching into the pack, {actor} snaps the activator on {item} and pitches it toward {target}!",
        "{actor} pulls {item} loose from their bandolier and lobs a desperate throw at {target}!",
        "Without hesitation, {actor} arms {item} from the pack and sends it arcing toward {target}!",
        "{actor} snatches {item} from their satchel and flings the explosive across the ruins at {target}!",
        "A quick grab from the pack—{actor} primes {item} and launches it dead at {target}!",
    ),
    "medi_kit": (
        "{actor} snaps open {item}, applying bio-sealant and trauma gel to recover {healed} HP!",
        "With frantic field skill, {actor} deploys {item} from the pack, stitching wounds for {healed} HP!",
        "Antiseptic mist hisses as {actor} uses {item}, restoring {healed} HP in the heat of battle!",
        "{actor} cracks a pack {item} and slaps Ancient trauma patches onto torn flesh (+{healed} HP)!",
        "Humming Ancient diagnostics guide {actor}'s hands as {item} mends {healed} HP of damage!",
        "{actor} pops open {item} mid-fight, stabilizing bleeding wounds for {healed} HP!",
    ),
    "stim_dose": (
        "{actor} slams {item} into their shoulder—adrenaline floods their veins (+3 PS, +1 DX)!",
        "A sharp pneumatic hiss from {item} jolts {actor} into hyper-alert combat overdrive (+3 PS, +1 DX)!",
        "{actor} cracks a pack {item} and injects pure Ancient combat stimulants—muscles surge with power!",
        "Heart hammering like a war drum, {actor} takes {item} and locks into razor-sharp reflexes (+3 PS, +1 DX)!",
        "{item} burns cold then hot through {actor}'s bloodstream, granting ferocious strength and speed!",
        "{actor} fires a pack {item} auto-injector—pain fades behind a roaring wave of combat adrenaline!",
    ),
    "equip_weapon": (
        "{actor} slings loose gear aside and draws {item} from their pack, ready for battle!",
        "With a sharp metallic snap, {actor} readies {item} straight from their combat pack!",
        "{actor} hauls {item} out of their satchel and locks into a fighting stance!",
        "No more holding back—{actor} unstraps {item} from the pack and brings it to bear!",
        "{actor} grabs {item} from their travel kit and hefts it into active combat readiness!",
        "Quick hands clear the pack as {actor} equips {item} right in the thick of the fight!",
    ),
    "equip_armor": (
        "{actor} rapidly cinches {item} from their pack, bolstering their wasteland defenses!",
        "Buckles snap tight as {actor} dons {item} straight from their combat pack!",
        "{actor} pulls {item} loose from their gear and straps it into place mid-encounter!",
        "Working fast under fire, {actor} throws on {item} to fortify their Armor Class!",
        "{actor} hauls {item} out of the pack and secures the protective plates!",
        "Straps lock shut as {actor} gears up with {item} from their travel satchel!",
    ),
    "accelera_dose": (
        "{actor} triggers {item} against their forearm—Ancient bio-accelerators knit torn flesh for {healed} HP!",
        "A crisp pneumatic click from {item} floods {actor}'s blood with rapid repair agents (+{healed} HP)!",
        "{actor} snaps open {item} mid-battle, surging cellular healing to recover {healed} HP!",
        "Cold silver mist from {item} seals jagged wounds across {actor}'s frame (+{healed} HP)!",
        "{actor} slams a pack {item} home—bruises fade and bleeding slows as {healed} HP returns!",
        "Pre-Cataclysm pharmaceuticals roar to life as {actor} uses {item}, restoring {healed} HP!",
    ),
    "cur_in_dose": (
        "{actor} fires {item} straight into their veins—miracle Ancient antitoxins purge every trace of venom and poison!",
        "A cool rush sweeps through {actor}'s blood as {item} neutralizes lethal toxins and breaks chemical paralysis!",
        "{actor} snaps open a pack {item}, flushing wasteland poison right out of their system in seconds!",
        "Miraculous Shadow Years chemistry kicks in—{item} cleanses {actor}'s bloodstream of all active drugs and venoms!",
        "Gasping with relief, {actor} injects {item} and watches the creeping toxin collapse harmlessly!",
        "{actor} deploys {item} from their travel kit—universal counter-agents restore clean, unpoisoned vigor!",
    ),
    "pain_reducer": (
        "{actor} presses {item} to their neck—searing nerve warnings vanish under a wave of numbing Ancient resilience!",
        "A sharp hiss from {item} blanks out every ache and laceration, fortifying {actor} with temporary combat grit!",
        "{actor} takes a pack {item}—agony dissolves into icy focus as temporary endurance bolsters their frame!",
        "Pre-war analgesics surge from {item}, letting {actor} shrug off fresh trauma and keep fighting through the pain!",
        "{actor} injects {item}, deadening pain receptors and pushing their wounded body past normal limits!",
        "Warm numbness floods {actor}'s limbs from {item}—they lock their jaw and stand ready to soak punishment!",
    ),
    "mind_booster": (
        "{actor} fires {item}—synapses blaze with crystalline clarity as Mental Strength surges by +3!",
        "A sharp violet tingle races up {actor}'s spine from {item}, sharpening psionic power and mental resistance (+3 MS)!",
        "{actor} injects a pack {item}—the wasteland slows into razor-sharp focus under heightened mental fortitude!",
        "Pre-Cataclysm nootropics ignite behind {actor}'s eyes via {item}, supercharging psychic focus (+3 MS)!",
        "Static hums around {actor}'s temples after taking {item}—their mind locks down like Ancient steel!",
        "{actor} cracks open {item} mid-fight, unlocking fierce cognitive speed and +3 Mental Strength!",
    ),
    "anti_radiation_serum": (
        "{actor} slams {item} home—chelating Ancient compounds scrub lethal fallout straight out of their cells!",
        "Metallic sickness ebbs in seconds as {actor} injects {item}, reversing acute wasteland radiation damage!",
        "{actor} cracks a pack {item} immediately after exposure, stabilizing irradiated tissue before necrosis sets in!",
        "Cold pale fluid from {item} courses through {actor}'s veins, purging hot isotopes and restoring lost vigor!",
        "Wasteland radiation burn cools rapidly as {actor} administers {item} from their survival satchel!",
        "{actor} triggers {item}—pre-war anti-rad stabilizers flush gamma sickness clean out of their bloodstream!",
    ),
    "energy_cloak": (
        "{actor} snaps the clasp on {item}—scintillating bands of Ancient light ripple across the cowl, defying every laser!",
        "Prismatic energy shimmers to life around {actor}'s shoulders as {item} powers up into a laser-proof shroud!",
        "{actor} pulls {item} from their pack and activates its cell—coherent beams will now slide harmlessly off its weave!",
        "Humming colors cascade down {actor}'s body as {item} wraps them in radiant Ancient protection against lasers!",
        "With a faint magnetic whine, {actor}'s {item} ignites in swirling hues, turning ruby fire into harmless glare!",
        "{actor} drapes and powers up {item}, vanishing behind a dazzling refractive curtain of pre-war energy!",
    ),
    "portent": (
        "{actor} flicks the switch on {item}—a translucent shelter dome hums into place, ready to absorb 5 HP of punishment!",
        "Solar capacitors whine as {actor} deploys {item}, raising a shimmering Ancient energy bubble around their stance!",
        "{actor} activates {item} from their combat pack—a glistening weather shield snaps up to soak incoming strikes!",
        "Dust bounces off a crisp pale hemisphere as {actor} powers {item}, buying precious shelter under fire!",
        "With a resonant thrum, {actor}'s {item} projects a compact pre-Cataclysm barrier across the rubble!",
        "{actor} fires up {item} mid-battle, throwing a gleaming emergency energy dome between themselves and disaster!",
    ),
    "mutation_bomb": (
        "{actor} arms {item} and hurls it straight at {target}—chaotic rainbow fallout detonates in a howling mutagenic storm!",
        "Grabbing {item} from the pack, {actor} pitches forbidden Shadow Years madness into {target}'s ranks!",
        "{actor} triggers {item} and dives low—an unstable sphere of flickering radiation erupts around {target}!",
        "Sirens chirp once on {item} before {actor} flings it at {target}, flooding the ruins with wild genetic fire!",
        "{actor} lobs {item} dead-center into {target}—warped violet light twists flesh and stone in an eerie blast!",
        "With grim wasteland desperation, {actor} unleashes {item} upon {target} in a crackling surge of pure mutation!",
    ),
    "aoe_bomb": (
        "{actor} arms {item} from the pack and pitches it into {target}'s pack—thunderous Ancient fire rocks the entire ruin!",
        "A deafening blast erupts as {actor} hurls {item} toward {target}, engulfing every nearby foe in roaring shockwaves!",
        "{actor} pulls the failsafe on {item} and flings it over the rubble—flames and concussive thunder sweep across {target}!",
        "Shattered concrete rains from the sky as {actor}'s {item} detonates right in the middle of {target}'s formation!",
        "No single target escapes—{actor} unleashes {item} straight at {target}, blanketing the battlefield in searing debris!",
        "With steady wasteland nerve, {actor} primes and lobs {item} at {target}, shaking the ruins in a massive detonation!",
    ),
}

# ---------------------------------------------------------------------------
# Combat Conditions & Field Effects Templates (6 distinct variants per event)
# Placeholders: {actor}, {target}, {source}, {amount}, {remaining}, {turns}
# ---------------------------------------------------------------------------

CONDITION_EVENT_TEMPLATES: dict[str, tuple[str, ...]] = {
    "stunned_skip": (
        "STUNNED! {actor} staggers blindly through the dust, nerve-locked and unable to strike this round!",
        "{actor} reels in violent spasms, its neural pathways scrambled—it forfeits its attack!",
        "Dazed and twitching, {actor} paws wildly at the air and misses its chance to retaliate!",
        "Static still jolts {actor}'s frame—completely stunned, the creature skips its turn!",
        "{actor} slumps to one knee in a stupor, too disoriented to mount an assault this round!",
        "Eyes glassy and limbs locked, {actor} can only shudder helplessly while its turn slips away!",
    ),
    "incapacitated_turn": (
        "INCAPACITATED! Drained hollow by the Death Field, {actor} lies nearly unconscious in the ash ({turns} turn(s) left)!",
        "{actor} gasps shallowly against the cracked rubble, utterly spent from psychic recoil ({turns} turn(s) left)!",
        "Darkness swims across {actor}'s vision—every muscle refuses to lift from the dust after the Death Field!",
        "Nearly unconscious on the wasteland floor, {actor} can do nothing but cling to breath ({turns} turn(s) left)!",
        "The brutal toll of the Death Field keeps {actor} pinned motionless in the grit this round!",
        "Ears ringing in necrotic silence, {actor} lies helplessly incapacitated while the battle rages on!",
    ),
    "incapacitated_recovered": (
        "BACK IN THE FIGHT! {actor} drags in a ragged breath, pushes off the ash, and climbs back to their boots!",
        "Consciousness snaps back sharply—{actor} shakes off the Death Field blackout and regains full control!",
        "With iron wasteland grit, {actor} rises from the dust, eyes clearing and ready to fight again!",
        "The crushing stupor breaks at last—{actor} steadies their stance and rejoins the battle!",
        "{actor} groans, grips their gear, and surges back upright as vitality floods their limbs!",
        "No longer helpless, {actor} shakes the ash from their brow and snaps back into combat readiness!",
    ),
    "bleeding_tick": (
        "HEMOPHILIA BLEED! Unclotted wounds seep crimson into the dust—{actor} loses {amount} HP!",
        "Blood wells steadily from {actor}'s open cuts as Hemophilia drains another {amount} HP!",
        "Without clotting agents, {actor}'s gashes refuse to seal, costing {amount} HP this round!",
        "A dark trail stains the rubble beneath {actor}'s boots—active bleeding claims {amount} HP!",
        "{actor} winces as relentless Hemophilia saps another {amount} HP of precious vitality!",
        "Warm blood continues to pour from {actor}'s wounds, stripping away {amount} HP!",
    ),
    "regeneration_tick": (
        "REGENERATION! Torn flesh ripples and knits closed across {actor}'s frame, restoring {amount} HP!",
        "Mutant cells divide at furious speed—{actor} regenerates {amount} HP right in the thick of combat!",
        "Jagged cuts seal into fresh pink skin as {actor}'s Regeneration mends {amount} HP!",
        "Wasteland vitality surges through {actor}'s veins, knitting {amount} HP of battle damage!",
        "Before the enemy's eyes, {actor}'s wounds draw shut—Regeneration recovers {amount} HP!",
        "Living tissue weaves itself back together as {actor} heals {amount} HP through mutant Regeneration!",
    ),
    "absorption_block": (
        "ABSORPTION SOAKS THE BLOW! {actor}'s shimmering buffer drinks {amount} damage from {source} ({remaining} HP left)!",
        "An amber flare ripples across {actor}'s skin as Absorption swallows {amount} damage from {source}!",
        "{source} crashes into {actor}, yet their Absorption matrix harmlessly soaks {amount} damage ({remaining} buffer left)!",
        "Mutant biology turns fury into fuel—{actor}'s Absorption absorbs {amount} from {source}!",
        "Sparks vanish inward as {actor}'s Absorption cushion catches {amount} damage from {source} ({remaining} HP left)!",
        "{actor} stands firm while Absorption drinks up {amount} damage from {source}, protecting their flesh!",
    ),
    "leeched_hp_block": (
        "LEECHED VITALITY ABSORBS THE HIT! {actor}'s stolen life buffer takes {amount} from {source} before real HP ({remaining} left)!",
        "Pale wisps of drained essence flare and burn away—{actor}'s leeched HP soaks {amount} from {source}!",
        "{source} slams into {actor}, stripping {amount} from their temporary Life Leech pool ({remaining} left)!",
        "Stolen vigor shields {actor}'s own flesh, absorbing {amount} damage from {source} without touching real HP!",
        "Parasitic vitality takes the brunt—{actor}'s leeched reserve cushions {amount} damage from {source}!",
        "The ghostly buffer from Life Leech flickers down by {amount} against {source}, sparing {actor}'s true HP ({remaining} left)!",
    ),
    "physical_reflection": (
        "PHYSICAL REFLECTION! {actor}'s mirror-sheen skin ricochets {source} straight back at {target} for {amount} damage!",
        "Dazzling energy rebounds off {actor}'s mutant hide—Physical Reflection hurls {source} back into {target}!",
        "With a crackling flash, {actor}'s Physical Reflection turns {source} right around onto {target} ({amount} damage)!",
        "No burn touches {actor}—their reflective skin bounces {source} howling back across the ruins into {target}!",
        "A blinding mirror-flare erupts from {actor}'s frame as Physical Reflection sends {source} slamming into {target}!",
        "{target} gets a brutal taste of its own firepower when {actor}'s Physical Reflection rebounds {source} for {amount} damage!",
    ),
    "mental_reflection": (
        "PSIONIC REFLECTION! {actor}'s mind mirrors {source} and snaps the psychic assault straight back into {target}'s skull ({amount} damage)!",
        "THOUGHT REBOUND! {actor} turns {target}'s own {source} inside out, hammering the attacker for {amount} damage!",
        "Invisible thunder boomerangs across the ruins—{actor}'s mental reflection bounces {source} squarely onto {target}!",
        "{target} shrieks as its own {source} slams back through the psychic link from {actor}'s Reflection!",
        "Like a diamond prism of pure will, {actor} reflects {source} right back into {target}'s reeling mind!",
        "Mental static snaps violently in reverse—{actor} echoes {source} straight back at {target} for {amount} damage!",
    ),
    "tear_gas_cloud": (
        "TEAR GAS CLOUD! Swirling chemical fog burns {target}'s eyes and lungs, ruining its aim ({turns} turn(s) left)!",
        "Acrid white vapor clings to the ruins—{target} coughs and weeps blindly inside {actor}'s tear gas haze!",
        "Choking pre-war riot gas blankets the battlefield, hampering {target}'s sight and balance ({turns} turn(s) left)!",
        "{target} wheezes and lashes out half-blind as stinging tear gas coils thickly across the rubble!",
        "Bitter chemical mist lingers over the fray, forcing {target} to fight through streaming eyes ({turns} turn(s) left)!",
        "Wasteland dust mixes with biting tear gas—{target} staggers and struggles to track its quarry!",
    ),
    "mutation_bomb": (
        "MUTATION BOMB DETONATES! Chaotic violet radiation washes over {target}, warping flesh in a howling mutagenic flash ({amount} damage)!",
        "FORBIDDEN FALLOUT! {actor}'s Mutation Bomb erupts across the ruins, drenching {target} in unstable genetic lightning!",
        "Prismatic shockwaves tear through {target} as the Mutation Bomb triggers wild Shadow Years cellular chaos!",
        "Reality hums and twists—the Mutation Bomb floods {target}'s position with searing, bizarre mutagenic energy!",
        "A blinding rainbow detonation engulfs {target}, battering its frame with unpredictable radioactive fury ({amount} damage)!",
        "Unstable Ancient isotopes explode across the rubble, scorching {target} in a surreal storm of mutant fire!",
    ),
}


# ---------------------------------------------------------------------------
# Public Narration Functions
# ---------------------------------------------------------------------------


def _sentence_case(text: str) -> str:
    if not text:
        return text
    return text[0].upper() + text[1:]


def narrate_combat_start(
    *,
    creature_name: str,
    count: int,
    first_actor: str,
    rng: random.Random | None = None,
) -> str:
    """Return vivid opening narration for a Combat Arena encounter."""
    is_plural = count > 1
    subject = f"{count}x {creature_name}" if is_plural else f"a lone {creature_name}"
    subject_cap = f"{count}x {creature_name}" if is_plural else f"A lone {creature_name}"
    ctx = {
        "subject": subject,
        "subject_cap": subject_cap,
        "actor_note": "spotting them first," if is_plural else "spotting the foe first,",
        "verb_emerge": "emerge" if is_plural else "emerges",
        "verb_appear": "burst" if is_plural else "bursts",
        "verb_close": "close" if is_plural else "closes",
        "verb_lock": "lock" if is_plural else "locks",
        "verb_surge": "surge" if is_plural else "surges",
        "verb_burst": "burst" if is_plural else "bursts",
        "verb_lunge": "lunge" if is_plural else "lunges",
        "verb_claim": "claim" if is_plural else "claims",
        "verb_beat": "beat" if is_plural else "beats",
        "verb_leap": "leap" if is_plural else "leaps",
        "verb_rush": "rush" if is_plural else "rushes",
        "verb_seize": "seize" if is_plural else "seizes",
    }
    if first_actor == "player":
        template = _pick(COMBAT_START_PLAYER_FIRST_TEMPLATES, rng)
        return _sentence_case(template.format(**ctx))
    template = _pick(COMBAT_START_MONSTER_FIRST_TEMPLATES, rng)
    return _sentence_case(template.format(**ctx))


def narrate_player_weapon_attack(
    *,
    attacker: str,
    weapon_name: str,
    weapon_id: str = "",
    damage_dice: str = "",
    target: str = "the target",
    hit: bool = False,
    damage: int = 0,
    target_defeated: bool = False,
    instant_kill: bool = False,
    special_effect: str | None = None,
    can_attack: bool = True,
    out_of_ammo: bool = False,
    immune_tag: str | None = None,
    rng: random.Random | None = None,
) -> str:
    """Return vivid 1978 Gamma World narration for a player weapon attack."""
    kind = classify_weapon_kind(weapon_name, weapon_id, damage_dice)
    ctx = {
        "attacker": attacker or "Explorer",
        "weapon": weapon_name,
        "target": target or "the target",
        "damage": damage,
        "immune_tag": immune_tag or "that attack",
    }

    if out_of_ammo:
        return _sentence_case(_pick(PLAYER_WEAPON_AMMO_EMPTY_TEMPLATES, rng).format(**ctx))
    if not can_attack:
        return _sentence_case(_pick(PLAYER_WEAPON_FATIGUE_TEMPLATES, rng).format(**ctx))
    if immune_tag:
        return _sentence_case(_pick(PLAYER_WEAPON_IMMUNE_TEMPLATES, rng).format(**ctx))
    if not hit:
        templates = PLAYER_WEAPON_MISS_TEMPLATES.get(kind, PLAYER_WEAPON_MISS_TEMPLATES["generic"])
        return _sentence_case(_pick(templates, rng).format(**ctx))
    if instant_kill:
        return _sentence_case(_pick(PLAYER_WEAPON_INSTANT_DEATH_TEMPLATES, rng).format(**ctx))
    if special_effect and damage <= 0:
        return _sentence_case(_pick(PLAYER_WEAPON_SPECIAL_TEMPLATES, rng).format(**ctx))
    if target_defeated:
        return _sentence_case(_pick(PLAYER_WEAPON_KILL_TEMPLATES, rng).format(**ctx))
    if damage >= 12:
        return _sentence_case(_pick(PLAYER_WEAPON_HEAVY_TEMPLATES, rng).format(**ctx))

    templates = PLAYER_WEAPON_HIT_TEMPLATES.get(kind, PLAYER_WEAPON_HIT_TEMPLATES["generic"])
    return _sentence_case(_pick(templates, rng).format(**ctx))


def narrate_player_mental_attack(
    *,
    attacker: str,
    mutation_name: str,
    target: str = "the target",
    hit: bool = False,
    damage: int = 0,
    target_defeated: bool = False,
    force_field_hp: int | None = None,
    no_effect: bool = False,
    on_cooldown: bool = False,
    is_defect: bool = False,
    immune_tag: str | None = None,
    backfired: bool = False,
    rng: random.Random | None = None,
) -> str:
    """Return vivid 1978 Gamma World narration for a player mental power."""
    category = classify_mental_power(mutation_name)
    ctx = {
        "attacker": attacker or "Explorer",
        "power": mutation_name,
        "target": target or "the target",
        "damage": damage,
        "barrier_hp": force_field_hp or 0,
        "immune_tag": immune_tag or "mental attacks",
    }

    if on_cooldown:
        return _sentence_case(_pick(PLAYER_MENTAL_TEMPLATES["cooldown"], rng).format(**ctx))
    if is_defect:
        return _sentence_case(_pick(PLAYER_MENTAL_TEMPLATES["defect"], rng).format(**ctx))
    if backfired:
        return _sentence_case(_pick(PLAYER_MENTAL_TEMPLATES["backfire"], rng).format(**ctx))
    if category == "force_field" and force_field_hp is not None:
        return _sentence_case(_pick(PLAYER_MENTAL_TEMPLATES["force_field"], rng).format(**ctx))
    if immune_tag:
        return _sentence_case(_pick(PLAYER_MENTAL_TEMPLATES["immune"], rng).format(**ctx))
    if no_effect:
        return _sentence_case(_pick(PLAYER_MENTAL_TEMPLATES["no_effect"], rng).format(**ctx))
    if not hit:
        return _sentence_case(_pick(PLAYER_MENTAL_TEMPLATES["resist"], rng).format(**ctx))

    base = _sentence_case(
        _pick(
            PLAYER_MENTAL_TEMPLATES.get(category, PLAYER_MENTAL_TEMPLATES["utility"]),
            rng,
        ).format(**ctx)
    )
    if target_defeated and damage > 0:
        return f"{base} {_sentence_case(ctx['target'])} collapses defeated!"
    return base


def narrate_physical_mutation_power(
    *,
    attacker: str,
    mutation_name: str,
    power_kind: str | None = None,
    target: str = "the target",
    hit: bool = True,
    damage: int = 0,
    target_defeated: bool = False,
    on_cooldown: bool = False,
    immune_tag: str | None = None,
    rng: random.Random | None = None,
) -> str:
    """Return vivid 1978 Gamma World narration for a player physical mutation power."""
    kind = (
        power_kind.strip().lower()
        if power_kind
        else classify_physical_power(mutation_name)
    )
    if kind not in PLAYER_PHYSICAL_MUTATION_HIT_TEMPLATES:
        kind = "generic"

    ctx = {
        "attacker": attacker or "Explorer",
        "power": mutation_name or "physical mutation",
        "target": target or "the target",
        "damage": damage,
        "immune_tag": immune_tag or "that attack",
    }

    if on_cooldown:
        return _sentence_case(_pick(PLAYER_PHYSICAL_MUTATION_COOLDOWN_TEMPLATES, rng).format(**ctx))
    if immune_tag:
        return _sentence_case(_pick(PLAYER_PHYSICAL_MUTATION_IMMUNE_TEMPLATES, rng).format(**ctx))
    if not hit:
        templates = PLAYER_PHYSICAL_MUTATION_MISS_TEMPLATES.get(
            kind,
            PLAYER_PHYSICAL_MUTATION_MISS_TEMPLATES["generic"],
        )
        return _sentence_case(_pick(templates, rng).format(**ctx))

    templates = PLAYER_PHYSICAL_MUTATION_HIT_TEMPLATES.get(
        kind,
        PLAYER_PHYSICAL_MUTATION_HIT_TEMPLATES["generic"],
    )
    base = _sentence_case(_pick(templates, rng).format(**ctx))
    if target_defeated and damage > 0:
        return f"{base} {_sentence_case(ctx['target'])} collapses defeated!"
    return base


def narrate_condition_event(
    *,
    event_kind: str,
    actor: str = "Explorer",
    target: str = "the foe",
    source: str = "the attack",
    amount: int = 1,
    remaining: int = 0,
    turns: int = 1,
    rng: random.Random | None = None,
) -> str:
    """Return vivid 1978 Gamma World narration for a combat condition or field effect."""
    key = event_kind.strip().lower() if event_kind else ""
    ctx = {
        "actor": actor or "Explorer",
        "target": target or "the foe",
        "source": source or "the attack",
        "amount": max(0, amount),
        "remaining": max(0, remaining),
        "turns": max(0, turns),
    }
    templates = CONDITION_EVENT_TEMPLATES.get(key)
    if not templates:
        return _sentence_case(f"{ctx['actor']} endures {ctx['source']} amid the wasteland fray!")
    return _sentence_case(_pick(templates, rng).format(**ctx))


def narrate_condition_tick(
    *,
    event_kind: str,
    actor: str = "Explorer",
    target: str = "the foe",
    source: str = "the attack",
    amount: int = 1,
    remaining: int = 0,
    turns: int = 1,
    rng: random.Random | None = None,
) -> str:
    """Return vivid 1978 Gamma World narration for a per-round condition tick."""
    return narrate_condition_event(
        event_kind=event_kind,
        actor=actor,
        target=target,
        source=source,
        amount=amount,
        remaining=remaining,
        turns=turns,
        rng=rng,
    )


def narrate_monster_attack(
    *,
    monster: str,
    attack_name: str,
    flavor_kind: str = "generic",
    target: str = "you",
    hit: bool = False,
    damage: int = 0,
    raw_damage: int = 0,
    carapace_halved: bool = False,
    force_field_absorbed: int = 0,
    remaining_force_field_hp: int = 0,
    force_field_broken: bool = False,
    rng: random.Random | None = None,
) -> str:
    """Return vivid 1978 Gamma World narration for a monster attack."""
    kind = flavor_kind.strip().lower() if flavor_kind else "generic"
    if kind not in MONSTER_HIT_TEMPLATES:
        kind = "generic"

    ctx = {
        "monster": monster,
        "attack": attack_name or "attack",
        "target": target,
        "damage": damage,
        "raw_damage": raw_damage,
        "absorbed": force_field_absorbed,
        "remaining": remaining_force_field_hp,
    }

    if not hit:
        return _sentence_case(
            _pick(MONSTER_MISS_TEMPLATES.get(kind, MONSTER_MISS_TEMPLATES["generic"]), rng).format(**ctx)
        )

    if force_field_absorbed > 0:
        if force_field_broken and damage > 0:
            return _sentence_case(_pick(MONSTER_FORCE_FIELD_SHATTER_TEMPLATES, rng).format(**ctx))
        return _sentence_case(_pick(MONSTER_FORCE_FIELD_FULL_TEMPLATES, rng).format(**ctx))

    if carapace_halved:
        return _sentence_case(_pick(MONSTER_CARAPACE_DEFLECT_TEMPLATES, rng).format(**ctx))

    return _sentence_case(
        _pick(MONSTER_HIT_TEMPLATES.get(kind, MONSTER_HIT_TEMPLATES["generic"]), rng).format(**ctx)
    )


def narrate_monster_morale(
    *,
    creature_name: str,
    retreated: bool,
    rng: random.Random | None = None,
) -> str:
    """Return vivid narration for a 1978 Morale check outcome."""
    templates = MORALE_BREAK_TEMPLATES if retreated else MORALE_HOLD_TEMPLATES
    return _sentence_case(_pick(templates, rng).format(creature=creature_name))


PARALYSIS_STILL_LOCKED_TEMPLATES: tuple[str, ...] = (
    "PARALYZED! Neurotoxin locks {actor}'s muscles rigid like rusted iron—unable to raise a weapon ({turns} turn(s) left)!",
    "{actor} strains furiously against the creeping venom, but numb limbs refuse to obey while the enemy closes in!",
    "Cold paralysis grips {actor}'s spine—weapons hang uselessly as the creature presses its advantage!",
    "{actor}'s jaw clenches against the toxic shock, fighting for breath while completely immobilized ({turns} turn(s) left)!",
    "The wasteland neurotoxin holds fast—{actor} cannot strike back this round!",
    "Pins and needles burn through locked muscles as {actor} struggles helplessly against the paralytic poison!",
)

PARALYSIS_RECOVERED_TEMPLATES: tuple[str, ...] = (
    "PARALYSIS BROKEN! {actor} burns through the neurotoxin with sheer grit and surges back into a fighting stance!",
    "Feeling floods back into numb hands—{actor} shakes off the paralytic venom and raises their weapon!",
    "{actor} snaps out of the toxic lockjaw, lungs heaving, ready to strike back!",
    "With a shuddering gasp, {actor} conquers the paralytic poison and regains full control!",
    "The wasteland venom finally fades—{actor} plants their boots in the ash and rejoins the fight!",
    "{actor}'s iron constitution breaks the paralysis—limbs unlock and battle resumes!",
)


def narrate_paralysis_recovery(
    *,
    actor: str,
    recovered: bool,
    turns_remaining: int = 0,
    rng: random.Random | None = None,
) -> str:
    """Return vivid narration for a per-round paralysis recovery attempt."""
    templates = PARALYSIS_RECOVERED_TEMPLATES if recovered else PARALYSIS_STILL_LOCKED_TEMPLATES
    return _sentence_case(
        _pick(templates, rng).format(
            actor=actor or "Explorer",
            turns=max(0, turns_remaining),
        )
    )


def narrate_inventory_use(
    *,
    actor: str,
    item_name: str,
    usable_type: str,
    target: str = "the target",
    healed: int = 0,
    rng: random.Random | None = None,
) -> str:
    """Return vivid narration for using a combat pack inventory item."""
    templates = INVENTORY_USE_TEMPLATES.get(usable_type, INVENTORY_USE_TEMPLATES["equip_weapon"])
    return _sentence_case(
        _pick(templates, rng).format(
            actor=actor or "Explorer",
            item=item_name,
            target=target or "the target",
            healed=healed,
        )
    )


# ---------------------------------------------------------------------------
# Phase 12: Companion Robot Ally Narration
# ---------------------------------------------------------------------------

COMPANION_START_TEMPLATES: tuple[str, ...] = (
    "Servos whine to combat pitch as {robot} glides into flanking position beside {explorer}, optical sensors locking onto hostile signatures!",
    "{robot} powers up its Ancient chassis beside {explorer}, amber targeting lenses snapping across the ruins!",
    "With a crisp mechanical chime, {robot} engages escort protocol and takes point ahead of {explorer}!",
    "{robot}'s anti-grav coils hum over the rubble as it sweeps the battlefield and readies weapons to defend {explorer}!",
    "Status diodes flare green across {robot}'s duralloy hull—{explorer}'s mechanical ally is locked on and combat-ready!",
)

COMPANION_ATTACK_HIT_TEMPLATES: dict[str, tuple[str, ...]] = {
    "laser": (
        "{robot}'s optical rangefinder chirps and fires a razor-sharp crimson beam from {weapon}, searing {target} for {damage} damage!",
        "Coherent Ancient light snaps from {robot}'s {weapon}, scorching a smoking line across {target} ({damage} damage)!",
        "{robot} tracks {target}'s stride effortlessly and drills it with {weapon} in a hiss of ozone ({damage} damage)!",
    ),
    "blaster": (
        "{robot} vents capacitor heat and unleashes a roaring plasma bolt from {weapon}, hammering {target} for {damage} damage!",
        "Blue-white Ancient fire erupts from {robot}'s {weapon}, blasting {target} backward across the rubble ({damage} damage)!",
        "{robot} locks firing gyros and punishes {target} with a blistering discharge from {weapon} ({damage} damage)!",
    ),
    "stun": (
        "{robot}'s {weapon} crackles with cerulean neural arcs, jolting {target} violently for {damage} damage!",
        "A rippling Ancient shock pulse leaps from {robot}'s {weapon}, wracking {target}'s nervous system ({damage} damage)!",
        "{robot} snaps {weapon} on target, flooding {target} with high-voltage stun energy ({damage} damage)!",
    ),
    "vibro": (
        "{robot}'s {weapon} shrieks at ultrasonic pitch and shears straight through {target}'s guard for {damage} damage!",
        "High-frequency sparks fly as {robot} lunges in and carves into {target} with its whining {weapon} ({damage} damage)!",
        "Servo-driven steel blurs—{robot} slices cleanly across {target} with {weapon} ({damage} damage)!",
    ),
    "energy": (
        "{robot} unleashes a searing burst from {weapon}, engulfing {target} in scorching Ancient energy ({damage} damage)!",
        "Thermal coils flare as {robot}'s {weapon} rakes straight across {target} for {damage} damage!",
        "{robot} opens fire with {weapon}, punishing {target} in a brilliant flare of wasteland heat ({damage} damage)!",
    ),
    "generic": (
        "{robot} drives its {weapon} into {target} with cold mechanical precision for {damage} damage!",
        "Hydraulic pistons snap forward as {robot} slams {weapon} squarely into {target} ({damage} damage)!",
        "{robot} pivots cleanly and strikes {target} hard with {weapon} ({damage} damage)!",
    ),
}

COMPANION_ATTACK_MISS_TEMPLATES: tuple[str, ...] = (
    "{robot} unleashes {weapon}, but {target} scrambles aside as sparks erupt across the ruined stone!",
    "{robot}'s targeting gyros track fast, yet {target} ducks clear of {weapon}'s arc!",
    "A burst from {robot}'s {weapon} chews up wasteland rubble inches behind {target}!",
    "{robot} fires {weapon} on the move, narrowly missing the darting {target}!",
)

COMPANION_ATTACK_KILL_TEMPLATES: tuple[str, ...] = (
    "TARGET NEUTRALIZED! {robot} finishes {target} with {weapon} ({damage} damage)—the beast collapses motionless in the ash!",
    "{robot}'s {weapon} delivers a lethal mechanical coup de grace ({damage} damage), dropping {target} dead on the spot!",
    "CLINICAL TAKEDOWN! {robot} locks on with {weapon} ({damage} damage) and puts a permanent end to {target}!",
)

COMPANION_MEDICAL_PATCH_TEMPLATES: tuple[str, ...] = (
    "EMERGENCY TRIAGE! {robot} darts beside {explorer}, deploying micro-sutures and bio-gel to restore +{healed} HP!",
    "{robot}'s med-telemetry chimes—its surgical manipulator seals {explorer}'s wounds with Ancient coagulant (+{healed} HP)!",
    "Vital signs critical—{robot} injects a field trauma patch into {explorer}, knitting torn flesh for +{healed} HP!",
    "{robot} pivots smoothly to {explorer}'s flank and administers an emergency Ancient med-spray (+{healed} HP)!",
)

COMPANION_SCREEN_FULL_TEMPLATES: tuple[str, ...] = (
    "ENERGY SCREEN HOLDS! {robot}'s shimmering barrier absorbs all {absorbed} damage from {monster}'s {attack} ({screen_left} Screen HP left)!",
    "Sparks ripple across {robot}'s translucent Energy Screen, soaking {absorbed} damage from {monster}'s {attack} with zero hull breach ({screen_left} Screen HP left)!",
    "{monster}'s {attack} splashes harmlessly against {robot}'s humming Energy Screen ({absorbed} absorbed, {screen_left} Screen HP remaining)!",
)

COMPANION_SCREEN_BREACH_TEMPLATES: tuple[str, ...] = (
    "ENERGY SCREEN SHATTERS! {robot}'s barrier absorbs {absorbed} damage from {monster}'s {attack}, but {damage} punches into the hull ({hp_left} HP left)!",
    "Blue arcs explode as {monster}'s {attack} collapses {robot}'s Energy Screen ({absorbed} absorbed) and gouges {damage} HP from its chassis ({hp_left} HP left)!",
)

COMPANION_HULL_HIT_TEMPLATES: tuple[str, ...] = (
    "CLANG! {monster}'s {attack} rips sparks from {robot}'s chassis for {damage} damage ({hp_left} HP left)!",
    "{monster} hammers {robot} with {attack}, denting Ancient alloy plating for {damage} damage ({hp_left} HP remaining)!",
    "Warning sirens chirp as {monster}'s {attack} gouges {damage} damage into {robot}'s frame ({hp_left} HP left)!",
)

COMPANION_DESTROYED_TEMPLATES: tuple[str, ...] = (
    "CRITICAL CHASSIS FAILURE! {monster}'s {attack} tears straight through {robot}'s power core—sparks fountain skyward as {robot} crashes down DESTROYED!",
    "{robot} SHATTERS! {monster}'s brutal {attack} collapses its Ancient frame in a shower of smoking circuitry—unit permanently DESTROYED!",
    "UNIT LOST! {robot}'s optical lenses flicker out under {monster}'s {attack}; the faithful machine slumps lifeless into the wasteland dust!",
)

COMPANION_IMMUNITY_TEMPLATES: dict[str, tuple[str, ...]] = {
    "mental": (
        "NO EFFECT! {monster}'s psychic assault washes uselessly across {robot}'s inorganic silicon logic circuits!",
        "IMMUNE! {robot} has no biological mind for {monster} to strike—its cold Ancient processors never even flicker!",
        "{monster} lashes out mentally, but {robot}'s shielded electronic core shrugs off the psionic wave completely!",
    ),
    "poison": (
        "POISON IMMUNE! {monster}'s venom beads harmlessly off {robot}'s sealed duralloy plating!",
        "NO BIOLOGICAL EFFECT! {robot}'s inorganic chassis completely ignores {monster}'s toxic venom!",
        "Toxin drips off scorched metal—{robot} has no bloodstream for {monster}'s poison to harm!",
    ),
    "radiation": (
        "RADIATION SHIELDED! {robot}'s hardened Ancient circuitry shrugs off {monster}'s biological radiation hazard!",
        "NO EFFECT! Hardened shielding protects {robot} from {monster}'s radioactive pulse!",
    ),
}


def narrate_companion_start(
    robot_name: str,
    explorer_name: str,
    rng: random.Random | None = None,
) -> str:
    """Return vivid 1978 opening narration when a companion robot enters combat."""
    return _sentence_case(
        _pick(COMPANION_START_TEMPLATES, rng).format(
            robot=robot_name or "Companion Robot",
            explorer=explorer_name or "Explorer",
        )
    )


def narrate_companion_attack(
    robot_name: str,
    weapon_name: str,
    target_name: str,
    hit: bool,
    damage: int,
    target_defeated: bool = False,
    stunned_turns: int = 0,
    flavor_kind: str = "generic",
    rng: random.Random | None = None,
) -> str:
    """Return vivid 1978 narration for a companion robot's attack."""
    ctx = {
        "robot": robot_name or "Companion Robot",
        "weapon": weapon_name or "weapon",
        "target": target_name or "the target",
        "damage": max(0, int(damage)),
    }
    if not hit:
        return _sentence_case(_pick(COMPANION_ATTACK_MISS_TEMPLATES, rng).format(**ctx))
    if target_defeated:
        return _sentence_case(_pick(COMPANION_ATTACK_KILL_TEMPLATES, rng).format(**ctx))

    kind = (flavor_kind or "generic").strip().lower()
    templates = COMPANION_ATTACK_HIT_TEMPLATES.get(
        kind, COMPANION_ATTACK_HIT_TEMPLATES["generic"]
    )
    line = _sentence_case(_pick(templates, rng).format(**ctx))
    if stunned_turns > 0:
        line = f"{line} {ctx['target']} locks up STUNNED for {stunned_turns} turn(s)!"
    return line


def narrate_companion_medical_patch(
    robot_name: str,
    explorer_name: str,
    healed_hp: int,
    rng: random.Random | None = None,
) -> str:
    """Return vivid 1978 narration when a companion robot administers an emergency Medical Patch."""
    return _sentence_case(
        _pick(COMPANION_MEDICAL_PATCH_TEMPLATES, rng).format(
            robot=robot_name or "Medical Robotoid",
            explorer=explorer_name or "Explorer",
            healed=max(0, int(healed_hp)),
        )
    )


def narrate_companion_damaged(
    robot_name: str,
    monster_name: str,
    attack_name: str,
    damage: int,
    screen_absorbed: int = 0,
    screen_left: int = 0,
    hp_left: int = 0,
    degraded_tier: int = 0,
    destroyed: bool = False,
    rng: random.Random | None = None,
) -> str:
    """Return vivid 1978 narration when a companion robot takes damage or is destroyed."""
    ctx = {
        "robot": robot_name or "Companion Robot",
        "monster": monster_name or "the foe",
        "attack": attack_name or "attack",
        "damage": max(0, int(damage)),
        "absorbed": max(0, int(screen_absorbed)),
        "screen_left": max(0, int(screen_left)),
        "hp_left": max(0, int(hp_left)),
    }
    if destroyed:
        return _sentence_case(_pick(COMPANION_DESTROYED_TEMPLATES, rng).format(**ctx))
    if screen_absorbed > 0 and damage <= 0:
        return _sentence_case(_pick(COMPANION_SCREEN_FULL_TEMPLATES, rng).format(**ctx))
    if screen_absorbed > 0 and damage > 0:
        base = _sentence_case(_pick(COMPANION_SCREEN_BREACH_TEMPLATES, rng).format(**ctx))
    else:
        base = _sentence_case(_pick(COMPANION_HULL_HIT_TEMPLATES, rng).format(**ctx))
    if degraded_tier > 0:
        base = f"{base} Systems degraded (-{degraded_tier} to-hit)!"
    return base


def narrate_companion_immunity(
    robot_name: str,
    monster_name: str,
    immunity_kind: str = "mental",
    rng: random.Random | None = None,
) -> str:
    """Return vivid 1978 narration when a companion robot ignores mental, poison, or radiation hazards."""
    key = (immunity_kind or "mental").strip().lower()
    templates = COMPANION_IMMUNITY_TEMPLATES.get(key, COMPANION_IMMUNITY_TEMPLATES["mental"])
    return _sentence_case(
        _pick(templates, rng).format(
            robot=robot_name or "Companion Robot",
            monster=monster_name or "the foe",
        )
    )


PLAYER_REST_RECOVERY_TEMPLATES: tuple[str, ...] = (
    "{actor} steps back into a tight defensive stance, catching their breath as steadiness returns to their grip on {weapon}!",
    "{actor} circles warily behind their guard, shaking the ache out of tired arms to recover leverage with {weapon}!",
    "Breathing hard amidst the ruins, {actor} lowers {weapon} for one tense melee turn to reclaim strength and poise!",
    "{actor} yields a pace and raises a careful guard, letting burning muscles ease so {weapon} feels lighter again!",
)

PLAYER_REST_HOLD_TEMPLATES: tuple[str, ...] = (
    "{actor} holds position in a cautious defensive guard, watching every shift across the rubble!",
    "{actor} steadies their stance and keeps their guard high, waiting for a cleaner opening!",
    "{actor} hunkers behind a defensive posture, conserving energy while tracking the enemy's movements!",
    "{actor} pauses the assault and raises a tight guard, reading the flow of the wasteland skirmish!",
)


def narrate_player_rest_turn(
    character_name: str,
    *,
    weapon_name: str | None = None,
    fatigue_before: int = 0,
    fatigue_after: int = 0,
    rng: random.Random | None = None,
) -> str:
    """Return vivid 1978 narration when an explorer rests or holds position to recover fatigue."""
    actor = character_name or "The explorer"
    if fatigue_before > 0 and fatigue_after < fatigue_before:
        return _sentence_case(
            _pick(PLAYER_REST_RECOVERY_TEMPLATES, rng).format(
                actor=actor,
                weapon=weapon_name or "their weapon",
            )
        )
    return _sentence_case(
        _pick(PLAYER_REST_HOLD_TEMPLATES, rng).format(
            actor=actor,
            weapon=weapon_name or "their weapon",
        )
    )
