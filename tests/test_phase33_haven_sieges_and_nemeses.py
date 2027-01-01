"""Phase 33: Milestone 6 — The Red Siren (Playable Haven Sieges & Wasteland Nemeses)."""

from __future__ import annotations

import copy
import random
from pathlib import Path

from fastapi.testclient import TestClient

from app.engine.characters import (
    Attributes,
    CharacterSheet,
    CharacterType,
    MutationEntry,
    compute_derived_modifiers,
)
from app.engine.data_store import load_game_data
from app.engine.expedition import (
    get_haven_outpost_state,
    resolve_expedition_choice,
    start_expedition,
)
from app.engine.haven_siege import (
    BASTION_PHASE_4_IMAGE,
    SIEGE_PHASE_IMAGES,
    abandon_haven_siege,
    get_haven_siege_status,
    perform_haven_siege_action,
    resolve_haven_siege_combat_return,
    start_haven_siege,
)
from app.engine.nemeses import (
    NEMESIS_CREW_SPECS,
    advance_nemeses_after_expedition,
    build_nemesis_combat_creature,
    get_campaign_nemeses_view,
    get_nemesis_in_sector,
    resolve_nemesis_clash_outcome,
)
from app.engine.solo_campaign import (
    perform_faction_clock_action,
    start_solo_campaign,
)
from app.engine.vehicles import buy_frontier_vehicle
from app.engine.world_lore import build_frontier_bulletin, build_world_codex_payload
from app.server.app import create_app
from app.server.config import Settings

REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_explorer(
    *,
    name: str = "Jax Vane",
    domars: int = 400,
    ps: int = 14,
    dx: int = 14,
    con: int = 14,
    intel: int = 16,
    ch: int = 16,
    with_mutation: bool = True,
    with_companion: bool = False,
) -> CharacterSheet:
    attrs = Attributes(
        mental_strength=14,
        intelligence=intel,
        dexterity=dx,
        charisma=ch,
        constitution=con,
        physical_strength=ps,
    )
    muts = (
        [
            MutationEntry(
                name="Energy Ray",
                category="physical",
                is_defect=False,
                description="Fires focused energy bursts.",
            )
        ]
        if with_mutation
        else []
    )
    companions = (
        [
            {
                "slug": "servo-guard-test",
                "name": "Tin-Hound 7",
                "current_hp": 30,
                "max_hp": 30,
                "energy_screen_hp": 10,
                "energy_screen_max_hp": 10,
                "security_stage": 2,
                "features": ["sensor_targeting"],
            }
        ]
        if with_companion
        else []
    )
    return CharacterSheet(
        name=name,
        character_type=CharacterType.HUMANOID,
        attributes=attrs,
        modifiers=compute_derived_modifiers(attrs, CharacterType.HUMANOID),
        max_hp=42,
        current_hp=26,
        armor_class=5,
        domars=domars,
        physical_mutations=muts,
        companions=companions,
    )


def _start_campaign(
    char: CharacterSheet,
    *,
    preset_id: str = "apocalypse-signal-2471",
    seed: int = 2471,
    clock_id: str | None = None,
    clock_segments: int = 0,
    haven_ranks: dict[str, int] | None = None,
    ng_plus_tier: str = "standard",
) -> CharacterSheet:
    _, updated = start_solo_campaign(
        char,
        preset_id=preset_id,
        ng_plus_tier=ng_plus_tier,
        seed_code=seed,
        rng=random.Random(seed),
    )
    camp = copy.deepcopy(updated.solo_campaign)
    assert isinstance(camp, dict)
    if haven_ranks:
        for fid, rank in haven_ranks.items():
            camp["haven_upgrades"][fid] = rank
        total = sum(int(v) for v in camp["haven_upgrades"].values())
        tier = 3 if total >= 9 else (2 if total >= 5 else (1 if total >= 2 else 0))
        label = {
            0: "Frontier Camp",
            1: "Fortified Outpost",
            2: "Regional Beacon",
            3: "Bastion of 2471",
        }[tier]
        camp["haven_prosperity"] = {
            "tier": tier,
            "label": label,
            "total_ranks": total,
            "max_ranks": 15,
        }
    if clock_id and clock_segments > 0:
        clk = camp["factions"]["clocks"][clock_id]
        clk["segments"] = clock_segments
        clk["status"] = "completed" if clock_segments >= 6 else "active"
    return updated.model_copy(deep=True, update={"solo_campaign": camp})


def _make_test_client(tmp_path: Path) -> TestClient:
    chars_dir = tmp_path / "characters"
    chars_dir.mkdir(parents=True, exist_ok=True)
    workshop_dir = tmp_path / "workshop"
    workshop_dir.mkdir(parents=True, exist_ok=True)
    campaigns_dir = tmp_path / "campaigns"
    campaigns_dir.mkdir(parents=True, exist_ok=True)
    settings = Settings(
        repo_root=REPO_ROOT,
        data_dir=REPO_ROOT / "data",
        characters_dir=chars_dir,
        legacy_characters_dir=tmp_path / "legacy_chars",
        workshop_dir=workshop_dir,
        images_dir=REPO_ROOT / "assets" / "images",
        web_dir=REPO_ROOT / "web",
        campaigns_dir=campaigns_dir,
    )
    return TestClient(create_app(settings))


def _url_to_disk_path(url: str) -> Path:
    assert url.startswith("/assets/images/"), f"Unexpected asset URL: {url}"
    rel = url.removeprefix("/assets/images/")
    return REPO_ROOT / "assets" / "images" / Path(rel)


def test_all_siege_and_nemesis_assets_exist_on_disk() -> None:
    urls: list[str] = [*SIEGE_PHASE_IMAGES, BASTION_PHASE_4_IMAGE]
    for spec in NEMESIS_CREW_SPECS:
        urls.append(spec["portrait_url"])
        urls.append(spec["emblem_url"])
    # Also verify all vanguard fallback portraits inside an initialized campaign.
    char = _start_campaign(_make_explorer())
    for clock in char.solo_campaign["factions"]["clocks"].values():
        camp_copy = copy.deepcopy(char.solo_campaign)
        camp_copy["factions"]["clocks"][clock["id"]]["segments"] = 6
        camp_copy["factions"]["clocks"][clock["id"]]["status"] = "completed"
        test_char = char.model_copy(deep=True, update={"solo_campaign": camp_copy})
        if clock["alignment"] in ("hostile", "ambitious"):
            res, _ = start_haven_siege(test_char, clock_id=clock["id"])
            vc = res["siege"]["vanguard_creature"]
            urls.append(vc["image_url"])
            urls.append(vc["emblem_url"])
    for url in sorted(set(urls)):
        path = _url_to_disk_path(url)
        assert path.is_file(), f"Missing asset on disk for URL {url}: {path}"


def test_red_siren_facility_bonuses_motor_pool_and_med_bay_rally() -> None:
    char = _make_explorer(domars=500, with_mutation=True, with_companion=True)
    # Buy Broken Spindle Alcohol Buggy (shield_hp=8 >= 6) so Motor Pool Ram choice unlocks!
    _, char = buy_frontier_vehicle(char, "frontier-alcohol-buggy")
    char = _start_campaign(
        char,
        clock_id="iron-society-blockade",
        clock_segments=6,
        haven_ranks={
            "watchtower": 2,
            "robot_bay": 2,
            "archive_hearth": 2,
            "med_bay": 1,
            "solar_bench": 1,
        },
    )

    status = get_haven_siege_status(char)
    assert status["red_siren_active"] is True
    assert len(status["urgent_clocks"]) == 1
    assert status["urgent_clocks"][0]["clock_id"] == "iron-society-blockade"
    assert status["haven_defenses"]["watchtower"]["auto_pass"] is True
    assert status["haven_defenses"]["robot_bay"]["auto_pass"] is True
    assert status["haven_defenses"]["archive_hearth"]["auto_pass"] is True
    assert status["haven_defenses"]["motor_pool_rig"] is not None
    assert status["haven_defenses"]["companion_robot"] is not None

    # Frontier bulletin highlights Red Siren first.
    bulletin = build_frontier_bulletin(load_game_data(REPO_ROOT / "data"), char)
    assert bulletin[0]["tag"] == "RED SIREN"

    start_res, char = start_haven_siege(char, clock_id="iron-society-blockade")
    siege = start_res["siege"]
    assert siege["is_red_siren"] is True
    # Since rust-vultures is aligned with the-iron-society and undefeated, it commands the Vanguard!
    assert siege["vanguard_creature"]["is_nemesis"] is True
    p0_ids = {c["id"] for c in siege["pending_choices"]}
    assert {"watchtower_volley", "motor_pool_ram", "perimeter_skirmish"} <= p0_ids

    # Phase 1: Watchtower R2+ auto-passes cleanly.
    r1, char = perform_haven_siege_action(None, char, "watchtower_volley", rng=random.Random(1))
    assert r1["outcome"] == "phase_succeeded"
    assert r1["siege"]["phase_index"] == 1
    p1_ids = {c["id"] for c in r1["siege"]["pending_choices"]}
    assert {"robot_turret", "companion_flank", "signature_mutation", "hold_palisade"} <= p1_ids

    # Phase 2: Robot Bay R2+ auto-passes cleanly.
    r2, char = perform_haven_siege_action(None, char, "robot_turret", rng=random.Random(2))
    assert r2["outcome"] == "phase_succeeded"
    assert r2["siege"]["phase_index"] == 2
    p2_ids = {c["id"] for c in r2["siege"]["pending_choices"]}
    assert {"archive_jam", "med_bay_rally", "solar_fence", "rally_militia"} <= p2_ids

    # First lower gate integrity artificially so we verify Med-Bay Rally restores up to +2 gate & HP!
    damaged_camp = copy.deepcopy(char.solo_campaign)
    damaged_camp["active_siege"]["gate_integrity"] = 10
    char = char.model_copy(deep=True, update={"solo_campaign": damaged_camp, "current_hp": 20})
    r3, char = perform_haven_siege_action(None, char, "med_bay_rally", rng=random.Random(3))
    assert r3["outcome"] == "phase_succeeded"
    assert r3["siege"]["phase_index"] == 3
    assert r3["siege"]["gate_integrity"] == 12
    assert char.current_hp > 20


def test_siege_victory_via_combined_barrage_and_vanguard_duel() -> None:
    data = load_game_data(REPO_ROOT / "data")
    # Run 1: combined_barrage victory
    char = _start_campaign(
        _make_explorer(domars=200, intel=18, ch=18),
        clock_id="iron-society-blockade",
        clock_segments=6,
        haven_ranks={"watchtower": 2, "robot_bay": 2, "archive_hearth": 2},
    )
    _, char = start_haven_siege(char, clock_id="iron-society-blockade")
    _, char = perform_haven_siege_action(data, char, "watchtower_volley", rng=random.Random(10))
    _, char = perform_haven_siege_action(data, char, "robot_turret", rng=random.Random(11))
    _, char = perform_haven_siege_action(data, char, "archive_jam", rng=random.Random(12))

    inv_before = len(char.inventory)
    xp_before = char.xp
    domars_before = char.domars
    win1, char = perform_haven_siege_action(data, char, "combined_barrage", rng=random.Random(42))
    assert win1["resolved"] is True
    assert win1["outcome"] == "victory"
    assert char.solo_campaign["active_siege"] is None
    assert char.solo_campaign["factions"]["clocks"]["iron-society-blockade"]["segments"] == 2
    assert char.solo_campaign["factions"]["clocks"]["iron-society-blockade"]["status"] == "active"
    assert char.xp - xp_before == 400
    assert char.domars - domars_before == 230  # 180 + 50 (gate >= 8)
    assert len(char.inventory) == inv_before + 1
    assert char.inventory[-1].relic_chart in ("B", "C")
    assert "Defender of Broken Spindle" in char.explorer_titles
    assert char.solo_campaign["sieges_won"] == 1

    # Run 2: duel_vanguard -> Combat Arena return victory grants "Bulwark of Haven"!
    camp2 = copy.deepcopy(char.solo_campaign)
    camp2["factions"]["clocks"]["purist-genetic-sweep"]["segments"] = 5
    camp2["factions"]["clocks"]["purist-genetic-sweep"]["status"] = "active"
    char = char.model_copy(deep=True, update={"solo_campaign": camp2})
    _, char = start_haven_siege(char, clock_id="purist-genetic-sweep")
    _, char = perform_haven_siege_action(data, char, "watchtower_volley", rng=random.Random(21))
    _, char = perform_haven_siege_action(data, char, "robot_turret", rng=random.Random(22))
    _, char = perform_haven_siege_action(data, char, "archive_jam", rng=random.Random(23))
    duel_res, char = perform_haven_siege_action(data, char, "duel_vanguard", rng=random.Random(24))
    assert duel_res["outcome"] == "awaiting_vanguard_combat"
    assert duel_res["launch_combat_creature"]["is_siege_vanguard"] is True

    win2, char = resolve_haven_siege_combat_return(data, char, outcome="victory", rng=random.Random(25))
    assert win2["outcome"] == "victory"
    assert char.solo_campaign["factions"]["clocks"]["purist-genetic-sweep"]["segments"] == 2
    assert "Bulwark of Haven" in char.explorer_titles
    assert char.solo_campaign["sieges_won"] == 2


def test_siege_abandon_and_breach_apply_bounded_tribute_and_reset_clock() -> None:
    char = _start_campaign(
        _make_explorer(domars=1000),
        clock_id="iron-society-blockade",
        clock_segments=6,
    )
    _, char = start_haven_siege(char, clock_id="iron-society-blockade")
    res, char = abandon_haven_siege(char)
    assert res["outcome"] == "breached"
    # Bounded tribute: min(80, int(1000 * 0.15)) = 80
    assert res["siege_summary"]["tribute_lost_domars"] == 80
    assert char.domars == 920
    assert char.solo_campaign["factions"]["clocks"]["iron-society-blockade"]["segments"] == 3
    assert char.solo_campaign["active_siege"] is None


def test_nemeses_lifecycle_scars_migration_and_bounty_titles() -> None:
    data = load_game_data(REPO_ROOT / "data")
    # Legacy campaign without 'nemeses' key gets lazily backfilled cleanly!
    legacy_char = _start_campaign(_make_explorer(domars=100), seed=3030)
    legacy_camp = copy.deepcopy(legacy_char.solo_campaign)
    legacy_camp.pop("nemeses", None)
    legacy_char = legacy_char.model_copy(deep=True, update={"solo_campaign": legacy_camp})
    nems = get_campaign_nemeses_view(legacy_char)
    assert len(nems) == 3
    assert {n["nemesis_id"] for n in nems} == {"rust-vultures", "pale-scalpel", "scrap-choir"}

    # Check Unit Null-9 energy screen & scaling.
    null9 = next(n for n in nems if n["nemesis_id"] == "scrap-choir")
    null9_creature = build_nemesis_combat_creature(null9, legacy_char)
    assert null9_creature["energy_screen_hp"] == 12
    assert null9_creature["is_nemesis"] is True

    # 1st victory on rust-vultures: escapes scarred, +60D bounty, grudge +1, +75D & +150 XP salvage!
    xp0 = legacy_char.xp
    dom0 = legacy_char.domars
    c1, char = resolve_nemesis_clash_outcome(
        legacy_char, "rust-vultures", outcome="victory", rng=random.Random(7)
    )
    assert c1["outcome"] == "escaped_scarred"
    assert c1["nemesis_defeated"] is False
    assert c1["scar_earned"]
    assert c1["new_grudge_level"] == 1
    assert c1["bounty_domars"] == 240  # 180 + 60
    assert char.domars - dom0 == 75
    assert char.xp - xp0 == 150
    assert "Wasteland Bounty Hunter" not in char.explorer_titles

    # Surviving Nemeses migrate after expedition.
    old_positions = {n["nemesis_id"]: n["current_sector_id"] for n in get_campaign_nemeses_view(char)}
    movements, char = advance_nemeses_after_expedition(
        char, last_sector_id="cinder-ridge-sector", rng=random.Random(99)
    )
    assert len(movements) >= 1
    new_positions = {n["nemesis_id"]: n["current_sector_id"] for n in get_campaign_nemeses_view(char)}
    assert new_positions != old_positions

    # 2nd decisive victory on rust-vultures: defeated, full 240D bounty, +300 XP, title granted!
    xp1 = char.xp
    dom1 = char.domars
    c2, char = resolve_nemesis_clash_outcome(
        char, "rust-vultures", outcome="victory", rng=random.Random(8)
    )
    assert c2["outcome"] == "defeated"
    assert c2["nemesis_defeated"] is True
    assert char.domars - dom1 == 240
    assert char.xp - xp1 == 300
    assert "Wasteland Bounty Hunter" in char.explorer_titles
    assert "Nemesis Breaker" not in char.explorer_titles

    # Defeat remaining 2 crews -> unlocks "Nemesis Breaker"!
    _, char = resolve_nemesis_clash_outcome(char, "pale-scalpel", outcome="victory", rng=random.Random(1))
    _, char = resolve_nemesis_clash_outcome(char, "pale-scalpel", outcome="victory", rng=random.Random(2))
    _, char = resolve_nemesis_clash_outcome(char, "scrap-choir", outcome="victory", rng=random.Random(3))
    final_res, char = resolve_nemesis_clash_outcome(char, "scrap-choir", outcome="victory", rng=random.Random(4))
    assert final_res["all_defeated"] is True
    assert "Nemesis Breaker" in char.explorer_titles

    # Verify World Codex & Haven expose nemeses cleanly.
    codex = build_world_codex_payload(data, char)
    assert len(codex["nemeses"]) == 3
    haven = get_haven_outpost_state(data, char)
    assert len(haven["nemeses"]) == 3


def test_rest_api_siege_codex_combat_and_expedition_nemesis_return(tmp_path: Path) -> None:
    with _make_test_client(tmp_path) as client:
        _run_rest_api_siege_and_nemesis_checks(client)


def _run_rest_api_siege_and_nemesis_checks(client: TestClient) -> None:
    starter = _make_explorer(name="Siren Tester", domars=400, ps=14, dx=15, con=14, intel=16, ch=16)
    create_res = client.post(
        "/api/characters",
        json={"character": starter.model_dump(mode="json")},
    )
    assert create_res.status_code == 201
    char_id = create_res.json()["id"]

    # Start campaign & upgrade Haven facilities through REST API? Set clock cleanly via save or clock ops!
    start_c = client.post(
        f"/api/campaign/{char_id}/start",
        json={"preset_id": "apocalypse-signal-2471", "seed": 2471},
    )
    assert start_c.status_code == 200

    # Codex includes nemeses and attaches active nemesis onto its current sector.
    codex_res = client.get(f"/api/world/codex?char_id={char_id}")
    assert codex_res.status_code == 200
    codex_data = codex_res.json()
    assert len(codex_data["nemeses"]) == 3
    assert any(sec.get("nemesis") is not None for sec in codex_data["sectors"])

    # Haven includes siege_status and nemeses.
    haven_res = client.get(f"/api/expedition/{char_id}/haven")
    assert haven_res.status_code == 200
    haven_data = haven_res.json()
    assert haven_data["siege_status"]["red_siren_active"] is False
    assert len(haven_data["nemeses"]) == 3

    # Siege GET works and starting without >=4/6 clock returns 400.
    assert client.get(f"/api/siege/{char_id}").status_code == 200
    assert client.post(f"/api/siege/{char_id}/start", json={}).status_code == 400

    # Pump Iron Society Blockade to 6/6 via store inside test client's app.state.
    store = client.app.state.character_store
    sheet = store.get_character(char_id)
    assert sheet is not None
    camp = copy.deepcopy(sheet.solo_campaign)
    camp["factions"]["clocks"]["iron-society-blockade"]["segments"] = 6
    camp["factions"]["clocks"]["iron-society-blockade"]["status"] = "completed"
    camp["haven_upgrades"]["watchtower"] = 2
    camp["haven_upgrades"]["robot_bay"] = 2
    camp["haven_upgrades"]["archive_hearth"] = 2
    camp["haven_prosperity"] = {
        "tier": 2,
        "label": "Regional Beacon",
        "total_ranks": 6,
        "max_ranks": 15,
    }
    store.save_character(sheet.model_copy(deep=True, update={"solo_campaign": camp}))

    s_start = client.post(f"/api/siege/{char_id}/start", json={"seed": 11})
    assert s_start.status_code == 200
    assert s_start.json()["siege"]["is_red_siren"] is True
    # Duplicate start returns 409.
    assert client.post(f"/api/siege/{char_id}/start", json={"seed": 11}).status_code == 409

    # Walk all 3 facility phases -> Phase 4 Vanguard Duel -> /api/combat/start -> /api/siege/{id}/combat-return!
    for choice in ("watchtower_volley", "robot_turret", "archive_jam"):
        a_res = client.post(f"/api/siege/{char_id}/action", json={"choice_id": choice, "seed": 5})
        assert a_res.status_code == 200
    duel_res = client.post(f"/api/siege/{char_id}/action", json={"choice_id": "duel_vanguard", "seed": 5})
    assert duel_res.status_code == 200
    vanguard = duel_res.json()["launch_combat_creature"]
    combat_res = client.post(
        "/api/combat/start",
        json={"creature_slug": vanguard["slug"], "char_id": char_id, "seed": 1},
    )
    assert combat_res.status_code == 200
    # Verify asset URL returned by siege vanguard is reachable HTTP 200!
    assert client.get(vanguard["image_url"]).status_code == 200
    assert client.get(vanguard["emblem_url"]).status_code == 200

    ret_res = client.post(f"/api/siege/{char_id}/combat-return", json={"outcome": "victory", "seed": 9})
    assert ret_res.status_code == 200
    assert ret_res.json()["outcome"] == "victory"
    assert ret_res.json()["siege_status"]["red_siren_active"] is False

    # Expedition Nemesis ambush -> combat-return scars Nemesis & bumps grudge!
    sheet = store.get_character(char_id)
    assert sheet is not None
    active_nem = next(n for n in get_campaign_nemeses_view(sheet) if n["nemesis_id"] == "rust-vultures")
    exp_res, sheet = start_expedition(
        client.app.state.game_data,
        sheet,
        sector_name=active_nem["current_sector_name"],
        seed=555,
    )
    exp = copy.deepcopy(exp_res["expedition"])
    nem_creature = build_nemesis_combat_creature(active_nem, sheet)
    exp["pending_event"] = {
        "id": "evt-nem-test",
        "event_type": "encounter",
        "is_nemesis": True,
        "nemesis_id": "rust-vultures",
        "nemesis_snapshot": active_nem,
        "title": f"Nemesis Ambush: {active_nem['display_name']}",
        "creature_slug": nem_creature["slug"],
        "creature_name": nem_creature["name"],
        "creature_image": nem_creature["image_url"],
        "custom_creature": nem_creature,
        "target_name": active_nem["display_name"],
        "resolved": False,
        "choices": [
            {"id": "fight_arena", "label": "Fight", "style": "danger"},
            {"id": "parley", "label": "Parley", "style": "secondary"},
            {"id": "evade", "label": "Evade", "style": "secondary"},
        ],
    }
    store.save_character(sheet.model_copy(deep=True, update={"expedition_state": exp}))

    # Verify /api/combat/start resolves pending Nemesis encounter automatically!
    nem_combat = client.post(
        "/api/combat/start",
        json={"creature_slug": nem_creature["slug"], "char_id": char_id, "seed": 2},
    )
    assert nem_combat.status_code == 200

    exp_ret = client.post(
        "/api/expedition/combat-return",
        json={
            "char_id": char_id,
            "outcome": "victory",
            "creature_name": nem_creature["name"],
            "encounter_id": "evt-nem-test",
            "seed": 7,
        },
    )
    assert exp_ret.status_code == 200
    assert exp_ret.json()["nemesis_result"]["outcome"] == "escaped_scarred"
    assert exp_ret.json()["nemesis_result"]["new_grudge_level"] == 1
    assert exp_ret.json()["nemesis_result"]["bounty_domars"] == 240

    # Verify parley cools grudge & reveals POI, and evade escalates grudge (+40D) via resolve_expedition_choice.
    sheet = store.get_character(char_id)
    assert sheet is not None
    nem_after_scar = next(n for n in get_campaign_nemeses_view(sheet) if n["nemesis_id"] == "rust-vultures")
    assert get_nemesis_in_sector(sheet, nem_after_scar["current_sector_id"]) is not None
    exp_parley_res, sheet_p = start_expedition(
        client.app.state.game_data,
        sheet,
        sector_name=nem_after_scar["current_sector_name"],
        force_replace=True,
        seed=777,
    )
    exp_p = copy.deepcopy(exp_parley_res["expedition"])
    nem_p_creature = build_nemesis_combat_creature(nem_after_scar, sheet_p)
    exp_p["pending_event"] = {
        "id": "evt-nem-parley",
        "event_type": "encounter",
        "is_nemesis": True,
        "nemesis_id": "rust-vultures",
        "title": f"Nemesis Ambush: {nem_after_scar['display_name']}",
        "creature_slug": nem_p_creature["slug"],
        "custom_creature": nem_p_creature,
        "target_name": nem_after_scar["display_name"],
        "resolved": False,
        "choices": [
            {"id": "fight_arena", "label": "Fight", "style": "danger"},
            {"id": "parley", "label": "Parley", "style": "secondary"},
            {"id": "evade", "label": "Evade", "style": "secondary"},
        ],
    }
    sheet_p = sheet_p.model_copy(deep=True, update={"expedition_state": exp_p})
    parley_out, sheet_p = resolve_expedition_choice(
        client.app.state.game_data, sheet_p, "parley", rng=random.Random(101)
    )
    assert parley_out["outcome"] in ("parley_success", "parley_failed")
    if parley_out["outcome"] == "parley_success":
        assert parley_out["event"]["nemesis_result"]["new_grudge_level"] == 0
        assert parley_out["event"]["nemesis_result"]["revealed_poi"] is True

    sheet_e = sheet.model_copy(deep=True, update={"expedition_state": copy.deepcopy(exp_p)})
    evade_out, sheet_e = resolve_expedition_choice(
        client.app.state.game_data, sheet_e, "evade", rng=random.Random(102)
    )
    if evade_out["outcome"] == "evade_success":
        assert evade_out["event"]["nemesis_result"]["new_grudge_level"] == 2
        assert evade_out["event"]["nemesis_result"]["bounty_domars"] == 280

    # Verify clock action completion triggers RED SIREN world event.
    camp = copy.deepcopy(sheet.solo_campaign)
    camp["factions"]["clocks"]["purist-genetic-sweep"]["segments"] = 5
    camp["factions"]["clocks"]["purist-genetic-sweep"]["status"] = "active"
    camp["haven_upgrades"]["archive_hearth"] = 1
    sheet = sheet.model_copy(deep=True, update={"solo_campaign": camp, "expedition_state": None, "domars": 300})
    _, sheet = perform_faction_clock_action(sheet, "purist-genetic-sweep", "support")
    assert any(ev.get("tag") == "RED SIREN" for ev in sheet.solo_campaign["frontier_memory"]["world_events"])
