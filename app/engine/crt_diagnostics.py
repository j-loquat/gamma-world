"""Retro-CRT Diagnostic Probe & Vault Stage I-V Hacking Terminal engine.

Pure Python rules module (zero FastAPI imports, zero mutable module globals).
All challenge/verification tokens use stateless HMAC-SHA256 signatures keyed
by an injected ``signing_key`` (generated per app lifespan on ``app.state``).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import random
import uuid
from typing import Any

# Immutable fallback key strictly for pure unit-test calls that omit signing_key.
_DEFAULT_TEST_SIGNING_KEY: bytes = b"gw-1978-crt-diagnostics-pure-unit-test-key"

_VALID_CHARTS: frozenset[str] = frozenset({"A", "B", "C"})

# Invertible 4x4 toggle matrix over GF(2): every relay configuration is solvable.
_SWITCH_MASKS: tuple[tuple[int, ...], ...] = (
    (0, 1),
    (1, 2),
    (2, 3),
    (0, 2, 3),
)


def _resolve_rng(rng: random.Random | None) -> random.Random:
    return rng if rng is not None else random.Random()


def _require_int(value: Any, name: str, *, min_value: int, max_value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer.")
    if value < min_value or value > max_value:
        raise ValueError(f"{name} must be between {min_value} and {max_value}, got {value}.")
    return value


def _sign_payload(payload: dict[str, Any], signing_key: bytes) -> str:
    """Serialize, base64url-encode, and HMAC-SHA256 sign a JSON payload."""
    if not isinstance(signing_key, (bytes, bytearray)) or len(signing_key) < 8:
        raise ValueError("signing_key must be bytes of length >= 8.")
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    body = base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
    sig_bytes = hmac.new(bytes(signing_key), body.encode("ascii"), hashlib.sha256).digest()
    sig = base64.urlsafe_b64encode(sig_bytes).rstrip(b"=").decode("ascii")
    return f"{body}.{sig}"


def _verify_payload(token: str, signing_key: bytes) -> dict[str, Any]:
    """Verify HMAC-SHA256 signature and return decoded JSON payload dict."""
    if not isinstance(token, str) or "." not in token:
        raise ValueError("Malformed CRT diagnostic token.")
    if not isinstance(signing_key, (bytes, bytearray)) or len(signing_key) < 8:
        raise ValueError("signing_key must be bytes of length >= 8.")
    parts = token.strip().split(".")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise ValueError("Malformed CRT diagnostic token.")
    body, provided_sig = parts
    expected_bytes = hmac.new(bytes(signing_key), body.encode("ascii"), hashlib.sha256).digest()
    expected_sig = base64.urlsafe_b64encode(expected_bytes).rstrip(b"=").decode("ascii")
    if not hmac.compare_digest(provided_sig, expected_sig):
        raise ValueError("CRT diagnostic token signature check failed.")
    padded = body + "=" * (-len(body) % 4)
    try:
        decoded = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
    except (ValueError, TypeError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("CRT diagnostic token payload could not be decoded.") from exc
    if not isinstance(decoded, dict):
        raise ValueError("CRT diagnostic token payload must be a JSON object.")
    return decoded


def evaluate_telemetry_profile(
    in_score: int,
    is_psh: bool = False,
    has_genius_capability: bool = False,
    has_molecular_understanding: bool = False,
    companion_name: str | None = None,
) -> dict[str, Any]:
    """Determine how cleanly a character reads Pre-Cataclysm 2322 CRT telemetry."""
    score = _require_int(in_score, "in_score", min_value=1, max_value=30)
    cleaned_companion = (companion_name or "").strip() or None

    if score >= 13 or is_psh or has_genius_capability or has_molecular_understanding:
        return {
            "mode": "clear_2322",
            "label": "2322 Telemetry Online",
            "hint": "Carrier locked. Clean harmonic and relay parity readouts available.",
            "companion_translator": None,
            "garbled": False,
        }
    if score <= 9 and cleaned_companion:
        return {
            "mode": "companion_translated",
            "label": f"{cleaned_companion} Relay Translation",
            "hint": (
                f"{cleaned_companion} filters the static and translates 2322 prompts "
                "into plain speech."
            ),
            "companion_translator": cleaned_companion,
            "garbled": False,
        }
    if score <= 9:
        return {
            "mode": "garbled_glyphs",
            "label": "Corrupted 2322 Signal",
            "hint": "Align visually by waveform overlap and relay lights; text labels are garbled.",
            "companion_translator": None,
            "garbled": True,
        }
    return {
        "mode": "partial_static",
        "label": "Degraded 2322 Carrier",
        "hint": "Partial carrier static masks diagnostic text. Confirm exact alignment.",
        "companion_translator": None,
        "garbled": False,
    }


def _manhattan_distance(a: dict[str, int], b: dict[str, int]) -> int:
    return (
        abs(int(a["freq"]) - int(b["freq"]))
        + abs(int(a["amp"]) - int(b["amp"]))
        + abs(int(a["phase"]) - int(b["phase"]))
    )


def build_artifact_probe_challenge(
    *,
    chart_id: str,
    current_node: str,
    in_score: int,
    is_psh: bool = False,
    has_genius_capability: bool = False,
    has_molecular_understanding: bool = False,
    companion_name: str | None = None,
    signing_key: bytes = _DEFAULT_TEST_SIGNING_KEY,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Generate a signed Artifact Diagnostic Oscilloscope Probe challenge."""
    norm_chart = (chart_id or "").strip().upper()
    if norm_chart not in _VALID_CHARTS:
        raise ValueError(f"Unknown examination chart '{chart_id}'. Expected A, B, or C.")
    norm_node = (current_node or "").strip()
    if not norm_node:
        raise ValueError("current_node must not be empty.")

    generator = _resolve_rng(rng)
    telemetry = evaluate_telemetry_profile(
        in_score,
        is_psh=is_psh,
        has_genius_capability=has_genius_capability,
        has_molecular_understanding=has_molecular_understanding,
        companion_name=companion_name,
    )

    target = {
        "freq": generator.randint(2, 6),
        "amp": generator.randint(2, 6),
        "phase": generator.randint(1, 7),
    }
    initial = dict(target)
    for _ in range(200):
        candidate = {
            "freq": generator.randint(1, 7),
            "amp": generator.randint(1, 7),
            "phase": generator.randint(1, 7),
        }
        if _manhattan_distance(candidate, target) >= 3:
            initial = candidate
            break
    else:
        initial = {
            "freq": 1 if target["freq"] >= 4 else 7,
            "amp": 1 if target["amp"] >= 4 else 7,
            "phase": 1 if target["phase"] >= 4 else 7,
        }

    max_error = 1 if telemetry["mode"] in ("clear_2322", "companion_translated") else 0
    challenge_id = f"probe-{uuid.UUID(int=generator.getrandbits(128)).hex[:12]}"
    challenge_payload = {
        "kind": "artifact_probe_challenge",
        "challenge_id": challenge_id,
        "chart_id": norm_chart,
        "current_node": norm_node,
        "target": target,
        "max_error": max_error,
        "telemetry_mode": telemetry["mode"],
    }
    challenge_token = _sign_payload(challenge_payload, signing_key)

    return {
        "challenge_id": challenge_id,
        "challenge_token": challenge_token,
        "chart_id": norm_chart,
        "current_node": norm_node,
        "telemetry": telemetry,
        "target": target,
        "initial": initial,
        "max_error": max_error,
    }


def verify_artifact_probe_solution(
    *,
    challenge_token: str,
    freq: int,
    amp: int,
    phase: int,
    signing_key: bytes = _DEFAULT_TEST_SIGNING_KEY,
) -> dict[str, Any]:
    """Verify submitted oscilloscope dial values and issue a signed probe modifier token."""
    payload = _verify_payload(challenge_token, signing_key)
    if payload.get("kind") != "artifact_probe_challenge":
        raise ValueError("Invalid token kind for artifact probe verification.")

    norm_chart = str(payload.get("chart_id") or "").strip().upper()
    norm_node = str(payload.get("current_node") or "").strip()
    challenge_id = str(payload.get("challenge_id") or "").strip()
    target = payload.get("target")
    if norm_chart not in _VALID_CHARTS or not norm_node or not challenge_id:
        raise ValueError("Artifact probe challenge token is missing required fields.")
    if not isinstance(target, dict):
        raise ValueError("Artifact probe challenge token target is malformed.")

    clean_freq = _require_int(freq, "freq", min_value=1, max_value=7)
    clean_amp = _require_int(amp, "amp", min_value=1, max_value=7)
    clean_phase = _require_int(phase, "phase", min_value=1, max_value=7)
    max_error = _require_int(payload.get("max_error"), "max_error", min_value=0, max_value=2)

    target_freq = _require_int(target.get("freq"), "target.freq", min_value=1, max_value=7)
    target_amp = _require_int(target.get("amp"), "target.amp", min_value=1, max_value=7)
    target_phase = _require_int(target.get("phase"), "target.phase", min_value=1, max_value=7)

    error = (
        abs(clean_freq - target_freq)
        + abs(clean_amp - target_amp)
        + abs(clean_phase - target_phase)
    )
    lock_pct = max(0, min(100, round(100 - error * 12)))
    matched = error <= max_error
    probe_modifier = -1 if matched else 1

    probe_payload = {
        "kind": "artifact_probe",
        "chart_id": norm_chart,
        "current_node": norm_node,
        "probe_modifier": probe_modifier,
        "challenge_id": challenge_id,
    }
    probe_token = _sign_payload(probe_payload, signing_key)

    if matched:
        summary = (
            f"Signal locked ({lock_pct}%, drift {error}/{max_error}). "
            "Diagnostic probe grants -1 on this examination roll."
        )
        telemetry_log = [
            f"PROBE LOCK // Chart {norm_chart} Node {norm_node}",
            f"SYNC F={clean_freq} A={clean_amp} P={clean_phase} (err={error} <= {max_error})",
            "RESULT: HARMONIC LOCK ACHIEVED -> EXAM ROLL -1",
        ]
    else:
        summary = (
            f"Signal misaligned ({lock_pct}%, drift {error}/{max_error}). "
            "Static interference adds +1 penalty on this examination roll."
        )
        telemetry_log = [
            f"PROBE DRIFT // Chart {norm_chart} Node {norm_node}",
            f"READ F={clean_freq} A={clean_amp} P={clean_phase} (err={error} > {max_error})",
            "RESULT: STATIC INTERFERENCE -> EXAM ROLL +1",
        ]

    return {
        "verified": True,
        "matched": matched,
        "lock_pct": lock_pct,
        "error": error,
        "probe_modifier": probe_modifier,
        "probe_token": probe_token,
        "summary": summary,
        "telemetry_log": telemetry_log,
    }


def validate_artifact_probe_token(
    *,
    probe_token: str,
    chart_id: str,
    current_node: str,
    signing_key: bytes = _DEFAULT_TEST_SIGNING_KEY,
) -> int:
    """Validate a signed probe modifier token for the exact chart and node."""
    payload = _verify_payload(probe_token, signing_key)
    if payload.get("kind") != "artifact_probe":
        raise ValueError("Invalid token kind for artifact probe.")

    norm_chart = (chart_id or "").strip().upper()
    norm_node = (current_node or "").strip()
    token_chart = str(payload.get("chart_id") or "").strip().upper()
    token_node = str(payload.get("current_node") or "").strip()
    if token_chart != norm_chart or token_node != norm_node:
        raise ValueError("Artifact probe token does not match the active chart and node.")

    modifier = payload.get("probe_modifier")
    if isinstance(modifier, bool) or not isinstance(modifier, int) or modifier not in (-1, 1):
        raise ValueError("Artifact probe token contains an invalid modifier.")
    return modifier


def _apply_switch_mask(nodes: list[bool], mask: tuple[int, ...] | list[int]) -> None:
    for idx in mask:
        nodes[idx] = not nodes[idx]


def build_vault_hack_challenge(
    *,
    delve_id: str,
    room_code: str,
    security_stage: int,
    in_score: int,
    is_psh: bool = False,
    companion_name: str | None = None,
    signing_key: bytes = _DEFAULT_TEST_SIGNING_KEY,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Generate a signed 4-node Relay Parity Lock challenge guaranteed solvable in <= 3 moves."""
    norm_delve = (delve_id or "").strip()
    norm_room = (room_code or "").strip().upper()
    if not norm_delve:
        raise ValueError("delve_id must not be empty.")
    if not norm_room:
        raise ValueError("room_code must not be empty.")

    stage = max(1, min(5, _require_int(security_stage, "security_stage", min_value=1, max_value=5)))
    generator = _resolve_rng(rng)
    telemetry = evaluate_telemetry_profile(
        in_score,
        is_psh=is_psh,
        companion_name=companion_name,
    )

    scramble_moves = 2 if stage <= 2 else 3
    solution_switches = sorted(generator.sample(range(len(_SWITCH_MASKS)), scramble_moves))
    initial_nodes = [True, True, True, True]
    for sw_idx in solution_switches:
        _apply_switch_mask(initial_nodes, _SWITCH_MASKS[sw_idx])

    max_moves = 5 if telemetry["mode"] in ("clear_2322", "companion_translated") else 4
    first_switch = solution_switches[0]
    if telemetry["mode"] == "clear_2322":
        hint_text = (
            f"Relay bus diagnostic: toggle switch {first_switch + 1} (index {first_switch}) "
            "as part of the parity sequence."
        )
    elif telemetry["mode"] == "companion_translated":
        hint_text = (
            f"{telemetry['companion_translator']} traces a fault on switch "
            f"{first_switch + 1} (index {first_switch})."
        )
    elif telemetry["mode"] == "partial_static":
        hint_text = "Carrier static obscures the fault trace. Bring all four relay nodes online."
    else:
        hint_text = "ERR//PARITY::0xFF — illuminate all four relay bus lamps before lockout."

    challenge_id = f"hack-{uuid.UUID(int=generator.getrandbits(128)).hex[:12]}"
    challenge_payload = {
        "kind": "vault_hack_challenge",
        "challenge_id": challenge_id,
        "delve_id": norm_delve,
        "room_code": norm_room,
        "security_stage": stage,
        "initial_nodes": initial_nodes,
        "switch_masks": [list(mask) for mask in _SWITCH_MASKS],
        "max_moves": max_moves,
    }
    challenge_token = _sign_payload(challenge_payload, signing_key)

    return {
        "challenge_id": challenge_id,
        "challenge_token": challenge_token,
        "delve_id": norm_delve,
        "room_code": norm_room,
        "security_stage": stage,
        "telemetry": telemetry,
        "initial_nodes": initial_nodes,
        "switch_masks": [list(mask) for mask in _SWITCH_MASKS],
        "max_moves": max_moves,
        "hint_text": hint_text,
    }


def verify_vault_hack_solution(
    *,
    challenge_token: str,
    moves: list[int],
    signing_key: bytes = _DEFAULT_TEST_SIGNING_KEY,
) -> dict[str, Any]:
    """Replay submitted switch presses against a signed Vault Relay Parity Lock."""
    payload = _verify_payload(challenge_token, signing_key)
    if payload.get("kind") != "vault_hack_challenge":
        raise ValueError("Invalid token kind for Vault hack verification.")

    delve_id = str(payload.get("delve_id") or "").strip()
    room_code = str(payload.get("room_code") or "").strip().upper()
    challenge_id = str(payload.get("challenge_id") or "").strip()
    initial_nodes = payload.get("initial_nodes")
    switch_masks = payload.get("switch_masks")
    max_moves = _require_int(payload.get("max_moves"), "max_moves", min_value=1, max_value=10)
    if (
        not delve_id
        or not room_code
        or not challenge_id
        or not isinstance(initial_nodes, list)
        or len(initial_nodes) != 4
        or not all(isinstance(n, bool) for n in initial_nodes)
        or not isinstance(switch_masks, list)
        or len(switch_masks) != len(_SWITCH_MASKS)
    ):
        raise ValueError("Vault hack challenge token payload is malformed.")

    if not isinstance(moves, list):
        raise ValueError("moves must be a list of switch indices.")
    if len(moves) > max_moves:
        raise ValueError(f"Too many moves submitted ({len(moves)} > max {max_moves}).")

    final_nodes = list(initial_nodes)
    for idx, move in enumerate(moves):
        sw_idx = _require_int(move, f"moves[{idx}]", min_value=0, max_value=len(switch_masks) - 1)
        mask = switch_masks[sw_idx]
        if not isinstance(mask, list) or not all(
            not isinstance(m, bool) and isinstance(m, int) and 0 <= m < 4 for m in mask
        ):
            raise ValueError("Vault hack challenge switch mask is malformed.")
        _apply_switch_mask(final_nodes, mask)

    solved = all(final_nodes)
    crt_hack_bonus = 2 if solved else -1

    hack_payload = {
        "kind": "vault_hack",
        "delve_id": delve_id,
        "room_code": room_code,
        "crt_hack_bonus": crt_hack_bonus,
        "challenge_id": challenge_id,
    }
    hack_token = _sign_payload(hack_payload, signing_key)

    if solved:
        summary = (
            f"Relay parity restored in {len(moves)}/{max_moves} moves. "
            "CRT Terminal Override grants +2 on this tech override check."
        )
        telemetry_log = [
            f"VAULT BUS // {delve_id} {room_code}",
            f"MOVES {moves} ({len(moves)}/{max_moves}) -> NODES [1, 1, 1, 1]",
            "RESULT: PARITY LOCK CLEARED -> TECH OVERRIDE +2",
        ]
    else:
        bits = [1 if n else 0 for n in final_nodes]
        summary = (
            f"Relay bus still faulted ({bits}) after {len(moves)}/{max_moves} moves. "
            "Static feedback imposes -1 on this tech override check."
        )
        telemetry_log = [
            f"VAULT BUS // {delve_id} {room_code}",
            f"MOVES {moves} ({len(moves)}/{max_moves}) -> NODES {bits}",
            "RESULT: STATIC FEEDBACK TRIPPED -> TECH OVERRIDE -1",
        ]

    return {
        "verified": True,
        "solved": solved,
        "final_nodes": final_nodes,
        "moves_used": len(moves),
        "crt_hack_bonus": crt_hack_bonus,
        "hack_token": hack_token,
        "summary": summary,
        "telemetry_log": telemetry_log,
    }


def validate_vault_hack_token(
    *,
    hack_token: str,
    delve_id: str,
    room_code: str,
    signing_key: bytes = _DEFAULT_TEST_SIGNING_KEY,
) -> int:
    """Validate a signed Vault relay hack token for the exact delve and room code."""
    payload = _verify_payload(hack_token, signing_key)
    if payload.get("kind") != "vault_hack":
        raise ValueError("Invalid token kind for Vault hack.")

    norm_delve = (delve_id or "").strip()
    norm_room = (room_code or "").strip().upper()
    token_delve = str(payload.get("delve_id") or "").strip()
    token_room = str(payload.get("room_code") or "").strip().upper()
    if token_delve != norm_delve or token_room != norm_room:
        raise ValueError("Vault hack token does not match the active delve and room.")

    bonus = payload.get("crt_hack_bonus")
    if isinstance(bonus, bool) or not isinstance(bonus, int) or bonus not in (-1, 2):
        raise ValueError("Vault hack token contains an invalid bonus.")
    return bonus
