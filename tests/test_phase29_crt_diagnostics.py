"""Phase 29 tests: Retro-CRT Diagnostic Probe & Vault Stage I-V Hacking Terminal.

Uses strictly isolated ``tmp_path`` stores so real ``characters/`` files are never touched.
"""

from __future__ import annotations

import itertools
import random
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.engine.characters import (
    Attributes,
    CharacterSheet,
    CharacterType,
    DerivedModifiers,
    MutationEntry,
)
from app.engine.crt_diagnostics import (
    build_artifact_probe_challenge,
    build_vault_hack_challenge,
    evaluate_telemetry_profile,
    validate_artifact_probe_token,
    validate_vault_hack_token,
    verify_artifact_probe_solution,
    verify_vault_hack_solution,
)
from app.engine.data_store import load_game_data
from app.engine.vault_delve import preview_vault_installation
from app.server.app import create_app
from app.server.config import APP_ROOT, REPO_ROOT, Settings


@pytest.fixture()
def isolated_client(tmp_path: Path) -> TestClient:
    settings = Settings(
        app_root=APP_ROOT,
        repo_root=REPO_ROOT,
        data_dir=REPO_ROOT / "data",
        web_dir=REPO_ROOT / "web",
        characters_dir=tmp_path / "characters",
        legacy_characters_dir=tmp_path / "legacy_empty",
        images_dir=REPO_ROOT / "assets" / "images",
        workshop_dir=tmp_path / "workshop",
        campaigns_dir=tmp_path / "campaigns",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        yield client


def _make_explorer(
    *,
    name: str = "Tala Probe",
    char_type: CharacterType = CharacterType.HUMANOID,
    in_score: int = 10,
    stage_id: int | None = None,
    psh_recognition: bool = False,
    mutations: list[MutationEntry] | None = None,
    companions: list[dict[str, Any]] | None = None,
) -> CharacterSheet:
    return CharacterSheet(
        name=name,
        character_type=char_type,
        stage_id=stage_id,
        attributes=Attributes(
            mental_strength=12,
            intelligence=in_score,
            dexterity=13,
            charisma=10,
            constitution=14,
            physical_strength=12,
        ),
        modifiers=DerivedModifiers(psh_robot_recognition=psh_recognition),
        max_hp=50,
        current_hp=50,
        armor_class=6,
        xp=0,
        domars=100,
        mental_mutations=mutations or [],
        companions=companions or [],
    )


def _save_explorer(client: TestClient, sheet: CharacterSheet) -> dict[str, Any]:
    resp = client.post(
        "/api/characters",
        json={"character": sheet.model_dump(mode="json")},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _solve_relay_min_moves(
    initial_nodes: list[bool],
    switch_masks: list[list[int]],
    max_depth: int = 3,
) -> list[int]:
    """Find a shortest sequence of switch indices solving the 4-node relay puzzle."""
    for depth in range(1, max_depth + 1):
        for combo in itertools.combinations(range(len(switch_masks)), depth):
            state = list(initial_nodes)
            for sw_idx in combo:
                for node_idx in switch_masks[sw_idx]:
                    state[node_idx] = not state[node_idx]
            if all(state):
                return list(combo)
    raise AssertionError(
        f"Puzzle {initial_nodes} with masks {switch_masks} not solvable in <= {max_depth} moves"
    )


def _find_wrong_moves(
    initial_nodes: list[bool],
    switch_masks: list[list[int]],
) -> list[int]:
    """Pick a single-switch move guaranteed to leave at least one node offline."""
    for sw_idx in range(len(switch_masks)):
        state = list(initial_nodes)
        for node_idx in switch_masks[sw_idx]:
            state[node_idx] = not state[node_idx]
        if not all(state):
            return [sw_idx]
    return []


def _start_vault_delve_for_char(
    client: TestClient,
    char_id: str,
    *,
    target_state: str = "active",
    min_stage: int = 2,
) -> dict[str, Any]:
    """Start an expedition placed directly on a Vault hex and enter the Vault delve."""
    data = load_game_data(REPO_ROOT / "data")
    chosen_exp: dict[str, Any] | None = None
    chosen_hex: dict[str, Any] | None = None

    for seed in range(1, 150):
        resp = client.post(
            "/api/expedition/start",
            json={
                "char_id": char_id,
                "sector_name": "Sector 7: The Shattered Spire",
                "force_replace": seed > 1,
                "seed": seed,
            },
        )
        assert resp.status_code == 200, resp.text
        exp = resp.json()["expedition"]
        vhex = next(h for h in exp["hexes"] if h.get("poi") == "vault_objective")
        preview = preview_vault_installation(
            sector_id=exp["sector_id"],
            sector_name=exp["sector_name"],
            seed=seed,
            q=int(vhex["q"]),
            r=int(vhex["r"]),
            data=data,
        )
        if (
            preview["operational_state"] == target_state
            and int(preview["security_stage"]) >= min_stage
        ):
            chosen_exp = exp
            chosen_hex = vhex
            break

    assert chosen_exp is not None and chosen_hex is not None
    chosen_hex["discovered"] = True
    chosen_hex["visited"] = True
    chosen_exp["current_q"] = int(chosen_hex["q"])
    chosen_exp["current_r"] = int(chosen_hex["r"])
    chosen_exp["pending_event"] = {
        "id": "evt-vault-arrival",
        "event_type": "vault_objective",
        "title": "Ancient Vault Located",
        "terrain": chosen_hex.get("terrain", "ruins"),
        "hex_coord": f"({chosen_hex['q']}, {chosen_hex['r']})",
        "resolved": False,
        "choices": [
            {
                "id": "enter_vault_delve",
                "label": "Enter Tomb of the Ancients",
                "style": "primary",
            }
        ],
    }
    put_resp = client.put(
        f"/api/characters/{char_id}",
        json={"expedition_state": chosen_exp},
    )
    assert put_resp.status_code == 200, put_resp.text

    enter_resp = client.post(
        "/api/expedition/vault-delve/start",
        json={"char_id": char_id, "seed": 7},
    )
    assert enter_resp.status_code == 200, enter_resp.text
    return enter_resp.json()["delve"]


# ---------------------------------------------------------------------------
# 1. Telemetry Profile Modes
# ---------------------------------------------------------------------------


def test_evaluate_telemetry_profile_all_four_modes() -> None:
    clear_in = evaluate_telemetry_profile(13)
    assert clear_in["mode"] == "clear_2322"
    assert clear_in["label"] == "2322 Telemetry Online"
    assert clear_in["garbled"] is False
    assert clear_in["companion_translator"] is None

    clear_psh = evaluate_telemetry_profile(6, is_psh=True)
    assert clear_psh["mode"] == "clear_2322"

    clear_genius = evaluate_telemetry_profile(8, has_genius_capability=True)
    assert clear_genius["mode"] == "clear_2322"

    clear_mol = evaluate_telemetry_profile(7, has_molecular_understanding=True)
    assert clear_mol["mode"] == "clear_2322"

    translated = evaluate_telemetry_profile(8, companion_name="BX-7")
    assert translated["mode"] == "companion_translated"
    assert translated["label"] == "BX-7 Relay Translation"
    assert translated["companion_translator"] == "BX-7"
    assert translated["garbled"] is False

    garbled = evaluate_telemetry_profile(9)
    assert garbled["mode"] == "garbled_glyphs"
    assert garbled["label"] == "Corrupted 2322 Signal"
    assert garbled["garbled"] is True
    assert garbled["companion_translator"] is None

    partial = evaluate_telemetry_profile(11)
    assert partial["mode"] == "partial_static"
    assert partial["label"] == "Degraded 2322 Carrier"
    assert partial["garbled"] is False
    assert partial["companion_translator"] is None


# ---------------------------------------------------------------------------
# 2. Pure Engine Sanity: Probe Distance, Relay Solvability, Token Tampering
# ---------------------------------------------------------------------------


def test_probe_challenge_distance_and_tolerance_across_seeds() -> None:
    for seed in range(20):
        ch_clear = build_artifact_probe_challenge(
            chart_id="B",
            current_node="A",
            in_score=14,
            rng=random.Random(seed),
        )
        t = ch_clear["target"]
        i = ch_clear["initial"]
        dist = abs(t["freq"] - i["freq"]) + abs(t["amp"] - i["amp"]) + abs(t["phase"] - i["phase"])
        assert dist >= 3
        assert ch_clear["max_error"] == 1
        assert ch_clear["telemetry"]["mode"] == "clear_2322"

    ch_garbled = build_artifact_probe_challenge(
        chart_id="C",
        current_node="A",
        in_score=7,
        rng=random.Random(42),
    )
    assert ch_garbled["max_error"] == 0
    assert ch_garbled["telemetry"]["mode"] == "garbled_glyphs"

    # Signing key mismatch must fail validation
    res = verify_artifact_probe_solution(
        challenge_token=ch_garbled["challenge_token"],
        freq=ch_garbled["target"]["freq"],
        amp=ch_garbled["target"]["amp"],
        phase=ch_garbled["target"]["phase"],
    )
    assert res["matched"] is True
    assert res["probe_modifier"] == -1
    assert (
        validate_artifact_probe_token(
            probe_token=res["probe_token"],
            chart_id="C",
            current_node="A",
        )
        == -1
    )
    with pytest.raises(ValueError):
        validate_artifact_probe_token(
            probe_token=res["probe_token"],
            chart_id="C",
            current_node="A",
            signing_key=b"wrong-signing-key-value",
        )


def test_vault_hack_solvable_in_at_most_three_moves_across_20_seeds() -> None:
    for seed in range(20):
        stage = (seed % 5) + 1
        ch = build_vault_hack_challenge(
            delve_id=f"delve-{seed}",
            room_code=f"R{(seed % 4) + 1}",
            security_stage=stage,
            in_score=14 if seed % 2 == 0 else 8,
            companion_name="Unit-9" if seed % 3 == 0 else None,
            rng=random.Random(seed + 100),
        )
        assert not all(ch["initial_nodes"]), f"Seed {seed} started already solved"
        solution = _solve_relay_min_moves(ch["initial_nodes"], ch["switch_masks"], max_depth=3)
        expected_min = 2 if stage <= 2 else 3
        assert len(solution) == expected_min

        verified = verify_vault_hack_solution(
            challenge_token=ch["challenge_token"],
            moves=solution,
        )
        assert verified["solved"] is True
        assert verified["crt_hack_bonus"] == 2
        assert (
            validate_vault_hack_token(
                hack_token=verified["hack_token"],
                delve_id=ch["delve_id"],
                room_code=ch["room_code"],
            )
            == 2
        )


# ---------------------------------------------------------------------------
# 3. Artifact Probe API Endpoints & End-to-End Examine Step Integration
# ---------------------------------------------------------------------------


def test_artifact_probe_api_and_examine_step_end_to_end(isolated_client: TestClient) -> None:
    # Character with low IN + active companion gets companion_translated telemetry.
    explorer = _make_explorer(
        name="Bran Relic",
        in_score=8,
        companions=[
            {
                "name": "SERVO-4",
                "status": "active",
                "current_hp": 18,
                "max_hp": 18,
                "security_stage": 1,
            }
        ],
    )
    saved = _save_explorer(isolated_client, explorer)
    char_id = saved["id"]

    start_resp = isolated_client.post(
        "/api/artifacts/probe/start",
        json={
            "chart_id": "B",
            "current_node": "A",
            "char_id": char_id,
            "seed": 19,
        },
    )
    assert start_resp.status_code == 200, start_resp.text
    challenge = start_resp.json()
    assert challenge["telemetry"]["mode"] == "companion_translated"
    assert challenge["telemetry"]["companion_translator"] == "SERVO-4"
    assert challenge["max_error"] == 1

    # Tampered challenge token is rejected (HTTP 400).
    tampered_challenge = challenge["challenge_token"][:-2] + (
        "AA" if not challenge["challenge_token"].endswith("AA") else "BB"
    )
    bad_verify = isolated_client.post(
        "/api/artifacts/probe/verify",
        json={
            "challenge_token": tampered_challenge,
            "freq": challenge["target"]["freq"],
            "amp": challenge["target"]["amp"],
            "phase": challenge["target"]["phase"],
        },
    )
    assert bad_verify.status_code == 400

    # Matched solution -> probe_modifier == -1
    good_verify = isolated_client.post(
        "/api/artifacts/probe/verify",
        json={
            "challenge_token": challenge["challenge_token"],
            "freq": challenge["target"]["freq"],
            "amp": challenge["target"]["amp"],
            "phase": challenge["target"]["phase"],
        },
    )
    assert good_verify.status_code == 200, good_verify.text
    good_data = good_verify.json()
    assert good_data["verified"] is True
    assert good_data["matched"] is True
    assert good_data["probe_modifier"] == -1
    assert good_data["lock_pct"] == 100

    # Misaligned solution -> probe_modifier == +1
    far_freq = 1 if challenge["target"]["freq"] >= 4 else 7
    far_amp = 1 if challenge["target"]["amp"] >= 4 else 7
    far_phase = 1 if challenge["target"]["phase"] >= 4 else 7
    bad_match = isolated_client.post(
        "/api/artifacts/probe/verify",
        json={
            "challenge_token": challenge["challenge_token"],
            "freq": far_freq,
            "amp": far_amp,
            "phase": far_phase,
        },
    )
    assert bad_match.status_code == 200, bad_match.text
    bad_data = bad_match.json()
    assert bad_data["verified"] is True
    assert bad_data["matched"] is False
    assert bad_data["probe_modifier"] == 1

    # Find a seed whose raw 1d10 roll is mid-range (4..7) so -1 and +1 are never clamped.
    mid_seed = 0
    for candidate_seed in range(1, 50):
        probe_roll = random.Random(candidate_seed).randint(1, 10)
        if 4 <= probe_roll <= 7:
            mid_seed = candidate_seed
            break
    assert mid_seed > 0

    base_step = isolated_client.post(
        "/api/artifacts/examine/step",
        json={
            "chart_id": "B",
            "current_node": "A",
            "in_score": 10,
            "seed": mid_seed,
        },
    )
    assert base_step.status_code == 200, base_step.text
    base_body = base_step.json()
    assert base_body["crt_probe_modifier"] == 0

    buffed_step = isolated_client.post(
        "/api/artifacts/examine/step",
        json={
            "chart_id": "B",
            "current_node": "A",
            "in_score": 10,
            "probe_token": good_data["probe_token"],
            "seed": mid_seed,
        },
    )
    assert buffed_step.status_code == 200, buffed_step.text
    buffed_body = buffed_step.json()
    assert buffed_body["crt_probe_modifier"] == -1
    assert buffed_body["raw_roll"] == base_body["raw_roll"]
    assert buffed_body["adjusted_roll"] == base_body["adjusted_roll"] - 1
    assert "CRT Probe -1" in buffed_body["log_entry"]

    penalized_step = isolated_client.post(
        "/api/artifacts/examine/step",
        json={
            "chart_id": "B",
            "current_node": "A",
            "in_score": 10,
            "probe_token": bad_data["probe_token"],
            "seed": mid_seed,
        },
    )
    assert penalized_step.status_code == 200, penalized_step.text
    pen_body = penalized_step.json()
    assert pen_body["crt_probe_modifier"] == 1
    assert pen_body["adjusted_roll"] == base_body["adjusted_roll"] + 1
    assert "CRT Probe +1" in pen_body["log_entry"]

    # Wrong chart rejected with HTTP 400.
    wrong_chart = isolated_client.post(
        "/api/artifacts/examine/step",
        json={
            "chart_id": "A",
            "current_node": "A",
            "in_score": 10,
            "probe_token": good_data["probe_token"],
            "seed": mid_seed,
        },
    )
    assert wrong_chart.status_code == 400

    # Wrong node rejected with HTTP 400.
    wrong_node = isolated_client.post(
        "/api/artifacts/examine/step",
        json={
            "chart_id": "B",
            "current_node": "B",
            "in_score": 10,
            "probe_token": good_data["probe_token"],
            "seed": mid_seed,
        },
    )
    assert wrong_node.status_code == 400

    # Tampered probe_token rejected with HTTP 400.
    tampered_probe = good_data["probe_token"][:-2] + (
        "AA" if not good_data["probe_token"].endswith("AA") else "BB"
    )
    bad_probe_step = isolated_client.post(
        "/api/artifacts/examine/step",
        json={
            "chart_id": "B",
            "current_node": "A",
            "in_score": 10,
            "probe_token": tampered_probe,
            "seed": mid_seed,
        },
    )
    assert bad_probe_step.status_code == 400


def test_artifact_probe_start_explicit_stats_and_validation(isolated_client: TestClient) -> None:
    resp = isolated_client.post(
        "/api/artifacts/probe/start",
        json={
            "chart_id": "A",
            "current_node": "A",
            "in_score": 11,
            "has_genius_capability": True,
            "seed": 5,
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["telemetry"]["mode"] == "clear_2322"

    bad_node = isolated_client.post(
        "/api/artifacts/probe/start",
        json={"chart_id": "A", "current_node": "NOPE", "in_score": 10},
    )
    assert bad_node.status_code == 400

    bad_char = isolated_client.post(
        "/api/artifacts/probe/start",
        json={"chart_id": "A", "current_node": "A", "char_id": "does-not-exist"},
    )
    assert bad_char.status_code == 404


# ---------------------------------------------------------------------------
# 4. Vault Hack API Endpoints & End-to-End tech_override Integration
# ---------------------------------------------------------------------------


def test_vault_hack_api_solvable_and_action_end_to_end(isolated_client: TestClient) -> None:
    # No Stage I.D. and non-PSH ensures tech_override uses the 2d6+IN check path.
    explorer = _make_explorer(
        name="Nora Breaker",
        char_type=CharacterType.HUMANOID,
        in_score=14,
        stage_id=None,
        psh_recognition=False,
    )
    saved = _save_explorer(isolated_client, explorer)
    char_id = saved["id"]

    # Confirm 20 distinct seeds via the API are all solvable in <= 3 moves.
    delve = _start_vault_delve_for_char(isolated_client, char_id, target_state="active", min_stage=2)
    room_code = delve["rooms"][delve["current_room_index"]]["code"]
    for seed in range(20):
        h_resp = isolated_client.post(
            "/api/expedition/vault-delve/hack/start",
            json={"char_id": char_id, "seed": seed + 300},
        )
        assert h_resp.status_code == 200, h_resp.text
        h_data = h_resp.json()
        assert h_data["delve_id"] == delve["delve_id"]
        assert h_data["room_code"] == room_code
        assert h_data["telemetry"]["mode"] == "clear_2322"
        sol = _solve_relay_min_moves(h_data["initial_nodes"], h_data["switch_masks"], max_depth=3)
        assert len(sol) <= 3

    # Start challenge used for verification & action checks.
    start_resp = isolated_client.post(
        "/api/expedition/vault-delve/hack/start",
        json={"char_id": char_id, "seed": 55},
    )
    assert start_resp.status_code == 200, start_resp.text
    challenge = start_resp.json()

    # Tampered challenge token -> HTTP 400.
    tampered_ch = challenge["challenge_token"][:-2] + (
        "AA" if not challenge["challenge_token"].endswith("AA") else "BB"
    )
    assert (
        isolated_client.post(
            "/api/expedition/vault-delve/hack/verify",
            json={"challenge_token": tampered_ch, "moves": [0]},
        ).status_code
        == 400
    )

    # Solved -> +2 bonus
    solution = _solve_relay_min_moves(challenge["initial_nodes"], challenge["switch_masks"], max_depth=3)
    solved_resp = isolated_client.post(
        "/api/expedition/vault-delve/hack/verify",
        json={"challenge_token": challenge["challenge_token"], "moves": solution},
    )
    assert solved_resp.status_code == 200, solved_resp.text
    solved_data = solved_resp.json()
    assert solved_data["verified"] is True
    assert solved_data["solved"] is True
    assert solved_data["crt_hack_bonus"] == 2
    assert solved_data["final_nodes"] == [True, True, True, True]

    # Unsolved -> -1 penalty
    wrong_moves = _find_wrong_moves(challenge["initial_nodes"], challenge["switch_masks"])
    unsolved_resp = isolated_client.post(
        "/api/expedition/vault-delve/hack/verify",
        json={"challenge_token": challenge["challenge_token"], "moves": wrong_moves},
    )
    assert unsolved_resp.status_code == 200, unsolved_resp.text
    unsolved_data = unsolved_resp.json()
    assert unsolved_data["verified"] is True
    assert unsolved_data["solved"] is False
    assert unsolved_data["crt_hack_bonus"] == -1

    # Tampered hack_token rejected on /vault-delve/action (HTTP 400).
    tampered_hack = solved_data["hack_token"][:-2] + (
        "AA" if not solved_data["hack_token"].endswith("AA") else "BB"
    )
    bad_action = isolated_client.post(
        "/api/expedition/vault-delve/action",
        json={
            "char_id": char_id,
            "choice_id": "tech_override",
            "crt_hack_token": tampered_hack,
            "seed": 11,
        },
    )
    assert bad_action.status_code == 400

    # Apply solved CRT hack token on tech_override and confirm +2 modifier recorded.
    # Also find a seed where 2d6 is low enough that without +2 it would fail or check detail explicitly.
    action_resp = isolated_client.post(
        "/api/expedition/vault-delve/action",
        json={
            "char_id": char_id,
            "choice_id": "tech_override",
            "crt_hack_token": solved_data["hack_token"],
            "seed": 11,
        },
    )
    assert action_resp.status_code == 200, action_resp.text
    action_body = action_resp.json()
    assert "CRT Terminal Override (+2)" in action_body["mechanics_line"]
    assert any(
        "CRT Terminal Override (+2)" in str(entry.get("mechanics") or "")
        for entry in action_body["delve"].get("log", [])
    )

    # Now we are in R2 (if R1 cleared) or still in R1; if we are in R2, the R1 hack_token must be rejected!
    new_delve = action_body["delve"]
    new_room_code = new_delve["rooms"][new_delve["current_room_index"]]["code"]
    if new_room_code != room_code:
        wrong_room_resp = isolated_client.post(
            "/api/expedition/vault-delve/action",
            json={
                "char_id": char_id,
                "choice_id": "tech_override",
                "crt_hack_token": solved_data["hack_token"],
                "seed": 12,
            },
        )
        assert wrong_room_resp.status_code == 400
        assert "does not match" in wrong_room_resp.json()["detail"]
    else:
        # Also test wrong-room explicitly by forging a fresh challenge in a second character's delve.
        other = _save_explorer(
            isolated_client,
            _make_explorer(name="Other Delver", in_score=12),
        )
        _start_vault_delve_for_char(isolated_client, other["id"], target_state="active", min_stage=2)
        wrong_delve_resp = isolated_client.post(
            "/api/expedition/vault-delve/action",
            json={
                "char_id": other["id"],
                "choice_id": "tech_override",
                "crt_hack_token": solved_data["hack_token"],
                "seed": 12,
            },
        )
        assert wrong_delve_resp.status_code == 400
        assert "does not match" in wrong_delve_resp.json()["detail"]

    # Verify unsolved (-1) penalty applies cleanly on a fresh explorer in R1.
    pen_char = _save_explorer(
        isolated_client,
        _make_explorer(name="Penalized Delver", in_score=10),
    )
    _start_vault_delve_for_char(isolated_client, pen_char["id"], target_state="active", min_stage=2)
    p_start = isolated_client.post(
        "/api/expedition/vault-delve/hack/start",
        json={"char_id": pen_char["id"], "seed": 88},
    ).json()
    p_wrong = _find_wrong_moves(p_start["initial_nodes"], p_start["switch_masks"])
    p_verify = isolated_client.post(
        "/api/expedition/vault-delve/hack/verify",
        json={"challenge_token": p_start["challenge_token"], "moves": p_wrong},
    ).json()
    assert p_verify["crt_hack_bonus"] == -1
    p_action = isolated_client.post(
        "/api/expedition/vault-delve/action",
        json={
            "char_id": pen_char["id"],
            "choice_id": "tech_override",
            "crt_hack_token": p_verify["hack_token"],
            "seed": 4,
        },
    )
    assert p_action.status_code == 200, p_action.text
    assert "CRT Static Interference (-1)" in p_action.json()["mechanics_line"]


def test_vault_hack_start_without_active_delve_returns_400(isolated_client: TestClient) -> None:
    saved = _save_explorer(isolated_client, _make_explorer(name="Idle Explorer"))
    resp = isolated_client.post(
        "/api/expedition/vault-delve/hack/start",
        json={"char_id": saved["id"]},
    )
    assert resp.status_code == 400
