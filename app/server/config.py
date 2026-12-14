"""Configuration and path settings for the Gamma World 1st Edition Companion."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = APP_ROOT.parent


@dataclass(frozen=True)
class Settings:
    """Application paths and runtime settings."""

    app_root: Path = APP_ROOT
    repo_root: Path = REPO_ROOT
    data_dir: Path = REPO_ROOT / "data"
    web_dir: Path = REPO_ROOT / "web"
    characters_dir: Path = REPO_ROOT / "characters"
    workshop_dir: Path = REPO_ROOT / "workshop_creatures"
    campaigns_dir: Path = REPO_ROOT / "campaigns"
    legacy_characters_dir: Path | None = None
    images_dir: Path = REPO_ROOT / "assets" / "images"


def load_settings() -> Settings:
    """Build Settings from environment overrides and repository defaults."""
    images_env = os.environ.get("GW_IMAGES_DIR")
    images_dir = (
        Path(images_env).expanduser().resolve()
        if images_env
        else REPO_ROOT / "assets" / "images"
    )
    workshop_env = os.environ.get("GW_WORKSHOP_DIR")
    workshop_dir = (
        Path(workshop_env).expanduser().resolve()
        if workshop_env
        else REPO_ROOT / "workshop_creatures"
    )
    campaigns_env = os.environ.get("GW_CAMPAIGNS_DIR")
    campaigns_dir = (
        Path(campaigns_env).expanduser().resolve()
        if campaigns_env
        else REPO_ROOT / "campaigns"
    )
    return Settings(
        app_root=APP_ROOT,
        repo_root=REPO_ROOT,
        data_dir=REPO_ROOT / "data",
        web_dir=REPO_ROOT / "web",
        characters_dir=REPO_ROOT / "characters",
        workshop_dir=workshop_dir,
        campaigns_dir=campaigns_dir,
        legacy_characters_dir=None,
        images_dir=images_dir,
    )
