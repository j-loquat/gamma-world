"""Pytest fixtures for Gamma World v2 test suite."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from app.server.app import create_app  # noqa: E402


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    """Provide a FastAPI TestClient with lifespan startup/shutdown executed."""
    app = create_app()
    with TestClient(app) as test_client:
        yield test_client
