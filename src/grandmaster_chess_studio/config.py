"""Application paths and configuration persistence."""
from __future__ import annotations

import json
import logging
from logging.handlers import RotatingFileHandler
import os
import sys
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any

APP_NAME = "GrandmasterChessStudio"
APP_DISPLAY_NAME = "Grandmaster Chess Studio"


def default_data_dir() -> Path:
    """Return a per-user, writable data directory (overridable for tests)."""
    override = os.environ.get("GCS_DATA_DIR")
    if override:
        return Path(override).expanduser()
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        return base / APP_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / APP_NAME


def project_root() -> Path:
    return Path(__file__).resolve().parents[2]


@dataclass
class EngineConfig:
    """Engine/profile configuration persisted to disk."""

    name: str = "Grandmaster Engine"
    depth: int = 12
    time_ms: int = 1500
    nodes: int = 0
    multipv: int = 3
    threads: int = 1
    hash_mb: int = 64
    use_stockfish: bool = True
    stockfish_path: str = ""
    elo_limit: int = 0  # 0 = full strength

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "EngineConfig":
        allowed = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in (data or {}).items() if k in allowed})


@dataclass
class AppConfig:
    """Top-level user configuration."""

    data_dir: str = ""
    engine: EngineConfig = field(default_factory=EngineConfig)
    board_theme: str = "Classic Walnut"
    piece_theme: str = "Cburnett"
    sound_enabled: bool = True
    show_coordinates: bool = True
    show_legal_targets: bool = True
    show_threats: bool = True
    animation_ms: int = 160
    auto_analysis: bool = True
    coach_enabled: bool = True
    player_name: str = "Player"
    difficulty_elo: int = 1600
    clock_minutes: int = 10
    clock_increment: int = 5

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["engine"] = self.engine.to_dict()
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AppConfig":
        data = data or {}
        cfg = cls()
        for key, value in data.items():
            if key == "engine" and isinstance(value, dict):
                cfg.engine = EngineConfig.from_dict(value)
            elif hasattr(cfg, key) and key != "data_dir":
                setattr(cfg, key, value)
        return cfg

    def resolved_data_dir(self) -> Path:
        return Path(self.data_dir).expanduser() if self.data_dir else default_data_dir()


class ConfigManager:
    """Loads/saves ``config.json`` and owns data directory bootstrap."""

    def __init__(self, data_dir: Path | None = None) -> None:
        self.data_dir = Path(data_dir) if data_dir else default_data_dir()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        (self.data_dir / "logs").mkdir(exist_ok=True)
        self.path = self.data_dir / "config.json"
        self.config = self._load()

    def _load(self) -> AppConfig:
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                return AppConfig.from_dict(raw)
            except (OSError, ValueError, TypeError):
                logging.getLogger(__name__).exception("Invalid config; using defaults")
        cfg = AppConfig(data_dir=str(self.data_dir))
        self.save(cfg)
        return cfg

    def save(self, cfg: AppConfig | None = None) -> None:
        if cfg is not None:
            self.config = cfg
        self.data_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.config.to_dict(), indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def db_path(self) -> Path:
        return self.data_dir / "studio.db"

    def pgn_dir(self) -> Path:
        d = self.data_dir / "games"
        d.mkdir(exist_ok=True)
        return d


def setup_logging(data_dir: Path) -> None:
    """Configure rotating file + console logging for the application."""
    log_dir = data_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "studio.log"
    handlers: list[logging.Handler] = [
        RotatingFileHandler(
            log_file,
            encoding="utf-8",
            maxBytes=2_000_000,
            backupCount=3,
        ),
    ]
    if os.environ.get("GCS_CONSOLE_LOG", "1") == "1":
        handlers.append(logging.StreamHandler())
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        handlers=handlers,
        force=True,
    )
