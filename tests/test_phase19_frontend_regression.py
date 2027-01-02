"""Phase 19 tests: Permanent automated cross-module frontend regression suite.

Boots an isolated live FastAPI server on an ephemeral port backed strictly by
``tmp_path`` for CharacterStore, WorkshopStore, and CampaignStore (never touching
real ``characters/``, ``workshop_creatures/``, or ``campaigns/``), then runs
``node tests/frontend_regression.mjs <base_url>`` which imports and executes the
ACTUAL unmodified production ES modules from ``web/js/`` across all 29 critical
cross-module browser workflows.
"""

from __future__ import annotations

import re
import shutil
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import uvicorn

from app.server.app import create_app
from app.server.config import REPO_ROOT, Settings


def _wait_for_health(base_url: str, timeout_seconds: float = 15.0) -> None:
    """Poll /api/health until the ephemeral local server is ready."""
    deadline = time.monotonic() + timeout_seconds
    health_url = f"{base_url}/api/health"
    last_err: Exception | None = None
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(health_url, timeout=1.5) as resp:
                if resp.status == 200:
                    return
        except (urllib.error.URLError, OSError) as exc:
            last_err = exc
        time.sleep(0.05)
    raise RuntimeError(f"Isolated FastAPI server did not become healthy at {health_url}: {last_err}")


def test_phase19_cross_module_frontend_regressions(tmp_path: Path) -> None:
    """Run all 29 live cross-module frontend workflows against an isolated FastAPI server."""
    node_bin = shutil.which("node")
    assert node_bin is not None, "Node.js is required to execute tests/frontend_regression.mjs"

    script_path = REPO_ROOT / "tests" / "frontend_regression.mjs"
    assert script_path.is_file(), f"Missing frontend regression harness: {script_path}"

    settings = Settings(
        data_dir=REPO_ROOT / "data",
        characters_dir=tmp_path / "characters",
        workshop_dir=tmp_path / "workshop",
        campaigns_dir=tmp_path / "campaigns",
        web_dir=REPO_ROOT / "web",
        images_dir=REPO_ROOT / "assets" / "images",
    )
    app = create_app(settings)

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", 0))
    port = int(sock.getsockname()[1])
    sock.listen(64)

    config = uvicorn.Config(
        app=app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
        access_log=False,
        ws="none",
    )
    server = uvicorn.Server(config=config)
    thread = threading.Thread(
        target=server.run,
        kwargs={"sockets": [sock]},
        daemon=True,
    )
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    try:
        _wait_for_health(base_url)

        proc = subprocess.run(
            [node_bin, str(script_path), base_url],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=90,
            check=False,
        )
        assert proc.returncode == 0, (
            f"frontend_regression.mjs failed (exit {proc.returncode}).\n"
            f"--- STDOUT ---\n{proc.stdout}\n"
            f"--- STDERR ---\n{proc.stderr}"
        )
        assert "ALL_FRONTEND_REGRESSION_WORKFLOWS_PASSED (29/29)" in proc.stdout, (
            f"Expected all 29 workflows to pass.\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    finally:
        server.should_exit = True
        thread.join(timeout=10.0)
        sock.close()


def _assert_balanced_css_braces(css_path: Path) -> None:
    """Verify balanced braces in a CSS file while ignoring comments and strings."""
    css_text = css_path.read_text(encoding="utf-8")
    depth = 0
    in_comment = False
    in_string: str | None = None
    i = 0
    length = len(css_text)
    while i < length:
        ch = css_text[i]
        nxt = css_text[i + 1] if i + 1 < length else ""
        if in_comment:
            if ch == "*" and nxt == "/":
                in_comment = False
                i += 2
                continue
            i += 1
            continue
        if in_string is not None:
            if ch == "\\":
                i += 2
                continue
            if ch == in_string:
                in_string = None
            i += 1
            continue
        if ch == "/" and nxt == "*":
            in_comment = True
            i += 2
            continue
        if ch in {'"', "'"}:
            in_string = ch
            i += 1
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            assert depth >= 0, f"Brace depth dipped below 0 in {css_path} at index {i}"
        i += 1
    assert not in_comment, f"Unclosed CSS comment in {css_path}"
    assert in_string is None, f"Unclosed CSS string in {css_path}"
    assert depth == 0, f"Unbalanced braces (final depth {depth}) in {css_path}"


def test_phase19_static_frontend_syntax_and_print_css() -> None:
    """Verify JS syntax, 4-layer CSS cascade order, balanced braces, and print isolation."""
    node_bin = shutil.which("node")
    assert node_bin is not None, "Node.js is required for syntax validation"

    js_files = sorted((REPO_ROOT / "web" / "js").rglob("*.js"))
    assert len(js_files) >= 12, f"Expected at least 12 JS modules, found {len(js_files)}"

    for js_file in js_files:
        proc = subprocess.run(
            [node_bin, "--check", str(js_file)],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        assert proc.returncode == 0, f"node --check failed for {js_file}:\n{proc.stderr}"

    index_html = (REPO_ROOT / "web" / "index.html").read_text(encoding="utf-8")
    hrefs = re.findall(r'<link\s+rel="stylesheet"\s+href="([^"]+)"', index_html)
    linked_files = [href.split("?", 1)[0].rsplit("/", 1)[-1] for href in hrefs]
    assert linked_files == [
        "theme.css",
        "expedition_haven.css",
        "campaigns_tactics.css",
        "print.css",
    ], f"Unexpected stylesheet cascade order in web/index.html: {linked_files}"

    css_files = sorted((REPO_ROOT / "web" / "styles").glob("*.css"))
    assert len(css_files) >= 4, f"Expected at least 4 CSS files, found {len(css_files)}"
    for css_file in css_files:
        _assert_balanced_css_braces(css_file)

    assert "mobile-thumb-dock" not in index_html, "web/index.html must not contain mobile-thumb-dock"
    app_js = (REPO_ROOT / "web" / "js" / "app.js").read_text(encoding="utf-8")
    assert "mobile-thumb-dock" not in app_js, "web/js/app.js must not contain mobile-thumb-dock"

    theme_css = (REPO_ROOT / "web" / "styles" / "theme.css").read_text(encoding="utf-8")
    assert "min-width: 1000px" in theme_css, (
        "web/styles/theme.css must declare the 1000px inner desktop width floor (for 1024x600 with OS scrollbar)"
    )

    sub_1024_re = re.compile(r"@media\s*[^{]*max-width\s*:\s*(\d+)px")
    for css_file in css_files:
        css_text = css_file.read_text(encoding="utf-8")
        for match in sub_1024_re.finditer(css_text):
            px = int(match.group(1))
            assert px >= 1024, (
                f"Sub-1024px mobile @media query (max-width: {px}px) found in {css_file.name}"
            )

    print_css = (REPO_ROOT / "web" / "styles" / "print.css").read_text(encoding="utf-8")
    assert "@media print" in print_css
    assert "body.is-printing-packet > *:not(#gw-print-packet-root)" in print_css
    assert ".print-page-break" in print_css
    assert "mobile-thumb-dock" not in print_css, (
        "web/styles/print.css must not reference removed mobile-thumb-dock"
    )
