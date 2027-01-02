"""Optional standalone headless browser smoke script for Gamma World Companion.

Run directly with:
    uv run python tests/playwright_smoke.py
Or without installing Playwright globally:
    uv run --with playwright python tests/playwright_smoke.py

Use ``--check-only`` to check whether Playwright is installed without launching a server.
"""

from __future__ import annotations

import argparse
import importlib
import socket
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

EXPECTED_CSS_FILES = (
    "/web/styles/theme.css",
    "/web/styles/expedition_haven.css",
    "/web/styles/campaigns_tactics.css",
    "/web/styles/print.css",
)


def _wait_for_health(base_url: str, timeout_seconds: float = 15.0) -> None:
    """Poll /api/health until the isolated local server responds with HTTP 200."""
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
    raise RuntimeError(f"Server did not become healthy at {health_url}: {last_err}")


def _launch_browser(playwright_obj: Any) -> Any:
    """Launch system Edge headless first, falling back to bundled Chromium."""
    try:
        return playwright_obj.chromium.launch(channel="msedge", headless=True)
    except Exception:
        return playwright_obj.chromium.launch(headless=True)


def _run_smoke_checks(base_url: str, sync_playwright_fn: Any) -> list[str]:
    """Execute 8 headless browser smoke checks against base_url."""
    passed: list[str] = []
    page_errors: list[str] = []
    css_statuses: dict[str, int] = {}

    with sync_playwright_fn() as p:
        browser = _launch_browser(p)
        try:
            context = browser.new_context(viewport={"width": 1280, "height": 860})
            page = context.new_page()
            page.on("pageerror", lambda err: page_errors.append(str(err)))

            def _on_response(response: Any) -> None:
                path = response.url.split("?", 1)[0]
                for css_path in EXPECTED_CSS_FILES:
                    if path.endswith(css_path):
                        css_statuses[css_path] = response.status

            page.on("response", _on_response)

            # 1. Initial load + 4 CSS layers HTTP 200
            page.goto(base_url, wait_until="networkidle")
            page.wait_for_selector("#module-root")
            for css_path in EXPECTED_CSS_FILES:
                status = css_statuses.get(css_path)
                if status != 200:
                    raise AssertionError(f"Expected HTTP 200 for {css_path}, got {status}")
            passed.append("1. Initial load and 4 CSS layers HTTP 200")

            # 2. Ctrl+K Command Palette search for "Badder"
            page.keyboard.press("Control+k")
            page.wait_for_selector("#command-palette-root")
            search_input = page.locator('#command-palette-root input[type="search"], #command-palette-root input[type="text"]').first
            search_input.fill("Badder")
            page.wait_for_timeout(150)
            palette_text = page.locator("#command-palette-root").inner_text()
            if "Badder" not in palette_text:
                raise AssertionError(f"Expected 'Badder' in Command Palette results, got: {palette_text[:200]}")
            page.keyboard.press("Escape")
            page.wait_for_timeout(100)
            passed.append("2. Ctrl+K Command Palette searches 'Badder'")

            # 3. ? Hotkeys Cheat-Sheet modal
            page.keyboard.press("?")
            page.wait_for_selector("#hotkeys-cheat-sheet")
            page.keyboard.press("Escape")
            page.wait_for_timeout(100)
            passed.append("3. '?' Hotkeys Cheat-Sheet opens and closes")

            # 4. Haven view
            page.goto(f"{base_url}/#haven", wait_until="networkidle")
            page.wait_for_timeout(150)
            if not page.locator("#module-root").inner_text().strip():
                raise AssertionError("#haven rendered empty #module-root")
            passed.append("4. Haven view renders")

            # 5. Wasteland view
            page.goto(f"{base_url}/#wasteland", wait_until="networkidle")
            page.wait_for_timeout(150)
            if not page.locator("#module-root").inner_text().strip():
                raise AssertionError("#wasteland rendered empty #module-root")
            passed.append("5. Wasteland view renders")

            # 6. Combat Arena view
            page.goto(f"{base_url}/#combat", wait_until="networkidle")
            page.wait_for_timeout(150)
            if not page.locator("#module-root").inner_text().strip():
                raise AssertionError("#combat rendered empty #module-root")
            passed.append("6. Combat Arena view renders")

            # 7. Referee Tools view
            page.click("#mode-toggle-btn")
            page.wait_for_timeout(200)
            mode_attr = page.locator("body").get_attribute("data-mode")
            if mode_attr != "referee":
                raise AssertionError(f"Expected body[data-mode='referee'], got {mode_attr!r}")
            if not page.locator("#module-root").inner_text().strip():
                raise AssertionError("#referee/live rendered empty #module-root")
            passed.append("7. Referee Tools mode switches and renders")

            # 8. Desktop minimum 1024x600 zero horizontal overflow & above-the-fold chrome check
            page.click("#mode-toggle-btn")
            page.set_viewport_size({"width": 1024, "height": 600})
            page.goto(f"{base_url}/#haven", wait_until="networkidle")
            page.wait_for_timeout(200)
            layout = page.evaluate(
                """() => {
                    const header = document.querySelector(".site-header");
                    const headerRect = header ? header.getBoundingClientRect() : null;
                    return {
                        scrollWidth: document.documentElement.scrollWidth,
                        innerWidth: window.innerWidth,
                        headerHeight: headerRect ? Math.round(headerRect.height) : 0,
                        hasMobileDock: Boolean(document.getElementById("mobile-thumb-dock")),
                    };
                }"""
            )
            if layout["scrollWidth"] > 1024:
                raise AssertionError(
                    f"Horizontal overflow at 1024x600: scrollWidth={layout['scrollWidth']} > 1024"
                )
            if layout["headerHeight"] <= 0 or layout["headerHeight"] > 90:
                raise AssertionError(
                    f"Header too tall at 1024x600: height={layout['headerHeight']}px (expected <= 90px)"
                )
            if layout["hasMobileDock"]:
                raise AssertionError("#mobile-thumb-dock must not exist in desktop-only DOM")
            passed.append(
                f"8. Desktop 1024x600 zero overflow (header {layout['headerHeight']}px, no mobile dock)"
            )

            if page_errors:
                raise AssertionError("Uncaught page errors:\n" + "\n".join(page_errors))
        finally:
            browser.close()
    return passed


def main(argv: list[str] | None = None) -> int:
    """Parse arguments, verify Playwright availability, and run smoke checks."""
    parser = argparse.ArgumentParser(description="Optional Playwright smoke check for Gamma World Companion.")
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Check whether Playwright is installed and exit without launching a browser.",
    )
    args = parser.parse_args(argv)

    try:
        pw_sync = importlib.import_module("playwright.sync_api")
    except ImportError:
        print(
            "Playwright is not installed. Run `uv add --dev playwright` or "
            "`uv run --with playwright python tests/playwright_smoke.py`."
        )
        return 0 if args.check_only else 2

    if args.check_only:
        print("Playwright is available.")
        return 0

    import uvicorn

    from app.server.app import create_app
    from app.server.config import Settings

    with tempfile.TemporaryDirectory(prefix="gw_pw_smoke_") as tmp_dir:
        tmp_path = Path(tmp_dir)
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
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()

        base_url = f"http://127.0.0.1:{port}"
        try:
            _wait_for_health(base_url)
            results = _run_smoke_checks(base_url, pw_sync.sync_playwright)
            for line in results:
                print(f"PASS: {line}")
            print(f"ALL_PLAYWRIGHT_SMOKE_CHECKS_PASSED ({len(results)}/8)")
            return 0
        finally:
            server.should_exit = True
            thread.join(timeout=10.0)
            sock.close()


if __name__ == "__main__":
    raise SystemExit(main())
