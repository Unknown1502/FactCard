"""Filesystem locations shared by services and the pipeline."""
from __future__ import annotations

from pathlib import Path

from app.core.config import Settings


def fixtures_root(settings: Settings) -> Path:
    if settings.fixtures_dir:
        return Path(settings.fixtures_dir)
    return Path(__file__).resolve().parents[4] / "fixtures"


def replay_path(settings: Settings, snapshot_id: str, replay_id: str) -> Path:
    return fixtures_root(settings) / snapshot_id / "replays" / f"{replay_id}.json"
