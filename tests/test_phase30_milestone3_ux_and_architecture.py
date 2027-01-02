"""Phase 30 tests: Milestone 3 UX, asset catalog, security, and architecture integrity."""

from __future__ import annotations

import ast
import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from fastapi.testclient import TestClient

from app.engine import (
    combat,
    combat_aftermath,
    combat_companion,
    combat_tactics,
    crt_diagnostics,
)
from app.server.app import create_app
from app.server.config import REPO_ROOT, Settings

EXPECTED_CSS_PATHS = [
    "/web/styles/theme.css",
    "/web/styles/expedition_haven.css",
    "/web/styles/campaigns_tactics.css",
    "/web/styles/print.css",
]

INNER_HTML_ASSIGN_RE = re.compile(r"\.(?:innerHTML|outerHTML)\s*=")
STYLESHEET_HREF_RE = re.compile(r'<link\s+rel="stylesheet"\s+href="([^"]+)"')
MODULE_SCRIPT_SRC_RE = re.compile(r'<script\s+type="module"\s+src="([^"]+)"')


@contextmanager
def _isolated_client(tmp_path: Path) -> Iterator[TestClient]:
    """Create a FastAPI TestClient backed strictly by temporary directories."""
    settings = Settings(
        data_dir=REPO_ROOT / "data",
        characters_dir=tmp_path / "characters",
        workshop_dir=tmp_path / "workshop",
        campaigns_dir=tmp_path / "campaigns",
        web_dir=REPO_ROOT / "web",
        images_dir=REPO_ROOT / "assets" / "images",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        yield client


def test_all_layered_css_and_index_assets_serve_200(tmp_path: Path) -> None:
    """Verify / serves all 4 CSS layers, module script, palette trigger, and desktop floor."""
    with _isolated_client(tmp_path) as client:
        index_resp = client.get("/")
        assert index_resp.status_code == 200
        assert "text/html" in index_resp.headers.get("content-type", "")
        html = index_resp.text

        assert 'id="command-palette-btn"' in html
        assert 'id="mobile-thumb-dock"' not in html

        css_hrefs = STYLESHEET_HREF_RE.findall(html)
        base_css_paths = [href.split("?", 1)[0] for href in css_hrefs]
        assert base_css_paths == EXPECTED_CSS_PATHS, (
            f"Expected CSS cascade order {EXPECTED_CSS_PATHS}, got {base_css_paths}"
        )

        for href in css_hrefs:
            resp = client.get(href)
            assert resp.status_code == 200, f"CSS asset failed: {href} ({resp.status_code})"
            content_type = resp.headers.get("content-type", "")
            assert "text/css" in content_type, f"Unexpected CSS content-type for {href}: {content_type}"
            assert resp.text.strip(), f"Empty CSS response for {href}"
            if href.split("?", 1)[0] == "/web/styles/theme.css":
                assert "min-width: 1000px" in resp.text, (
                    "theme.css must declare the 1000px inner desktop width floor (for 1024x600 with OS scrollbar)"
                )

        script_srcs = MODULE_SCRIPT_SRC_RE.findall(html)
        assert any(src.split("?", 1)[0] == "/web/js/app.js" for src in script_srcs), (
            f"Expected /web/js/app.js module script in index.html, got {script_srcs}"
        )
        for src in script_srcs:
            resp = client.get(src)
            assert resp.status_code == 200, f"Script asset failed: {src} ({resp.status_code})"
            content_type = resp.headers.get("content-type", "")
            assert "javascript" in content_type, (
                f"Unexpected JS content-type for {src}: {content_type}"
            )
            assert resp.text.strip(), f"Empty JS response for {src}"


def test_complete_image_asset_catalog_serves_200(tmp_path: Path) -> None:
    """Verify every static asset across all image catalogs serves HTTP 200 via FastAPI."""
    images_root = REPO_ROOT / "assets" / "images"
    scenes = sorted((images_root / "scenes").glob("*.webp"))
    alliances = sorted((images_root / "alliances").glob("*.webp"))
    items = sorted((images_root / "items").glob("*.webp"))
    creatures = sorted((images_root / "creatures").glob("*.png"))
    robots = sorted((images_root / "robots").glob("*.webp"))
    npcs = sorted(path for path in (images_root / "npcs").iterdir() if path.is_file())

    assert len(scenes) == 42, f"Expected 42 scene webp files, found {len(scenes)}"
    assert len(alliances) == 13, f"Expected 13 alliance webp files, found {len(alliances)}"
    assert len(items) >= 105, f"Expected at least 105 item webp files, found {len(items)}"
    assert len(creatures) == 48, f"Expected 48 creature png files, found {len(creatures)}"
    # Repo currently stores 3 companion tier portraits under assets/images/robots/.
    assert len(robots) == 3, f"Expected 3 companion robot webp files, found {len(robots)}"
    assert len(npcs) == 5, f"Expected 5 NPC portrait files, found {len(npcs)}"

    all_assets = [
        *scenes,
        *alliances,
        *items,
        *creatures,
        *robots,
        *npcs,
    ]

    with _isolated_client(tmp_path) as client:
        failures: list[str] = []
        for asset_path in all_assets:
            rel_url = "/assets/images/" + asset_path.relative_to(images_root).as_posix()
            resp = client.get(rel_url)
            content_type = resp.headers.get("content-type", "")
            if resp.status_code != 200 or not content_type.startswith("image/") or not resp.content:
                failures.append(f"{rel_url} -> {resp.status_code} ({content_type}, {len(resp.content)}B)")
        assert not failures, "Image assets failed to serve:\n" + "\n".join(failures)


def test_zero_innerhtml_and_pure_engine_isolation() -> None:
    """Enforce zero innerHTML/outerHTML assignments in JS and zero FastAPI imports in engine."""
    js_files = sorted((REPO_ROOT / "web" / "js").rglob("*.js"))
    assert js_files, "Expected JavaScript modules under web/js/"

    unsafe_dom_hits: list[str] = []
    for js_file in js_files:
        text = js_file.read_text(encoding="utf-8")
        for line_no, line in enumerate(text.splitlines(), start=1):
            if INNER_HTML_ASSIGN_RE.search(line):
                rel = js_file.relative_to(REPO_ROOT).as_posix()
                unsafe_dom_hits.append(f"{rel}:{line_no}: {line.strip()}")
    assert not unsafe_dom_hits, "Forbidden innerHTML/outerHTML assignment found:\n" + "\n".join(
        unsafe_dom_hits
    )

    engine_files = sorted((REPO_ROOT / "app" / "engine").glob("*.py"))
    assert engine_files, "Expected Python modules under app/engine/"

    fastapi_hits: list[str] = []
    for py_file in engine_files:
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "fastapi" or alias.name.startswith("fastapi."):
                        rel = py_file.relative_to(REPO_ROOT).as_posix()
                        fastapi_hits.append(f"{rel}:{node.lineno}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                if module == "fastapi" or module.startswith("fastapi."):
                    rel = py_file.relative_to(REPO_ROOT).as_posix()
                    fastapi_hits.append(f"{rel}:{node.lineno}: from {module} import ...")
    assert not fastapi_hits, "FastAPI import found inside pure engine module:\n" + "\n".join(
        fastapi_hits
    )


def test_modularized_combat_submodules_import_and_parity() -> None:
    """Verify combat submodules import cleanly and combat.py re-exports preserve identity."""
    companion_exports = [
        "_apply_energy_screen",
        "_clamp",
        "_estimate_dice_avg",
        "_match_companion_attack_immunity",
        "build_companion_start_entries",
        "compute_companion_degradation_tier",
        "narrate_companion_turn_entry",
        "resolve_companion_medical_patch",
        "resolve_companion_robot_turn",
        "resolve_monster_attack_against_companion",
    ]
    for name in companion_exports:
        assert getattr(combat, name) is getattr(combat_companion, name), (
            f"combat.{name} does not match combat_companion.{name}"
        )

    aftermath_exports = [
        "_decrement_inventory_index",
        "resolve_combat_aftermath",
        "resolve_incapacitated_turn",
        "resolve_inventory_item_use",
        "resolve_paralysis_recovery",
        "resolve_player_rest_turn",
    ]
    for name in aftermath_exports:
        assert getattr(combat, name) is getattr(combat_aftermath, name), (
            f"combat.{name} does not match combat_aftermath.{name}"
        )

    tactics_reexports = [
        "build_tactical_arena_context",
        "compute_monster_range_modifiers",
        "compute_weapon_range_modifiers",
    ]
    for name in tactics_reexports:
        assert getattr(combat, name) is getattr(combat_tactics, name), (
            f"combat.{name} does not match combat_tactics.{name}"
        )

    for name in ("resolve_combat_maneuver", "resolve_terrain_prop"):
        assert callable(getattr(combat_tactics, name)), f"combat_tactics.{name} is not callable"

    for name in (
        "evaluate_telemetry_profile",
        "build_artifact_probe_challenge",
        "verify_artifact_probe_solution",
        "validate_artifact_probe_token",
        "build_vault_hack_challenge",
        "verify_vault_hack_solution",
        "validate_vault_hack_token",
    ):
        assert callable(getattr(crt_diagnostics, name)), f"crt_diagnostics.{name} is not callable"
