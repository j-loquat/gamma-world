# Repository Guidelines (Gamma World 1st Edition Companion)

These guidelines cover making safe, consistent changes to this repository. Read `DOCUMENTATION.md` before changing shared modules or endpoints, and update it if behavior changes.

## Project Structure & Key Files
- `run.py`: Local CLI entrypoint (`uv run python run.py`).
- `app/engine/`: Pure Python 1978 Gamma World rules modules (no FastAPI imports; injectable `random.Random` for deterministic tests):
  - `dice.py`, `data_store.py`, `creatures.py`, `characters.py`, `character_store.py`, `equipment.py`, `artifacts.py`, `workshop.py`, `workshop_store.py`, `matrices.py`, `encounters.py`, `combat.py`, `combat_catalog.py`, `combat_flavor.py`, `experience.py`, `survival.py`, `expedition.py`, `expedition_flavor.py`.
- `app/server/`: FastAPI app factory (`app.py`), settings (`config.py`), optional BYOK AI bridge (`ai_bridge.py`), and modular routers (`routers/characters.py`, `artifacts.py`, `workshop.py`, `referee.py`, `combat.py`, `expedition.py`).
- `data/`: Verified 1978 1st Edition rulebook JSON files and `backstory.md`.
- `web/`: Zero-build, zero-CDN dark forest & gold vanilla HTML/CSS/ES modules (`index.html`, `styles/theme.css`, `js/app.js`, `js/modules/*.js`).
- `assets/images/`: Organized PNG and WebP artwork (`creatures/`, `characters/`, `robots/`, `ui/`, `items/`).
- `characters/`: Saved character JSON files and `characters/portraits/`.
- `tests/`: Automated pytest suite (`test_phase1.py` through `test_phase13_expedition_api.py`).

## Running & Dev Commands
- `uv run python run.py`: Start local server on `http://127.0.0.1:8000` (Swagger at `/docs`).
- `uv run python run.py --reload --port 8000`: Auto-reload dev loop.
- `uv run pytest tests -v`: Run full automated test suite.
- `uv run ruff check app tests run.py`: Lint Python code.

## Security & Architecture Conventions
- **Never mount the repository root as static files.** Only `web/`, `assets/images/`, and `characters/portraits/` are mounted.
- **No mutable module globals.** Load immutable `GameData` and `CharacterStore` inside FastAPI `lifespan` on `app.state`.
- **Safe DOM rendering only.** Never use `innerHTML` with untrusted strings; use the `el()` helper in `web/js/app.js`, and never pass `null` to native `Element.prototype.append()`.
- **Strict ID validation.** Character IDs and creature slugs are validated against allowlist regexes and resolved strictly inside their base directories.
- **Zero required API keys.** The app must boot and run 100% offline without `GOOGLE_API_KEY`.
- **Desktop-Only Browser Standard.** Minimum usable PC viewport is `1024 × 600` (`body { min-width: 1000px; }` to fit cleanly inside `1024px` windows with OS vertical scrollbars, paired with `@media (max-width: 1180px)` compact-desktop and `@media (max-height: 700px)` short-desktop rules in `web/styles/theme.css`). Do not add sub-1024px mobile layouts or phone thumb docks.
- Never commit `.env` or API keys.

## Coding Style
- PEP 8, 4-space indentation, `snake_case` everywhere across Python and JSON APIs, PascalCase for Pydantic models.
- Type hints on all public functions and endpoints.
- Keep `data/` JSON files clean and faithful to `Gamma World (original Rules)_text.pdf`.
