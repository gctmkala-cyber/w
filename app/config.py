from __future__ import annotations

import dataclasses
import pathlib
from typing import Any, Dict

import yaml


CONFIG_PATH = pathlib.Path("config.yaml")


@dataclasses.dataclass
class DelaySettings:
    send_min_seconds: float = 4.0
    send_max_seconds: float = 9.0
    pause_every_n: int = 12
    pause_min_minutes: float = 2.5
    pause_max_minutes: float = 5.0

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DelaySettings":
        base = cls()
        if not data:
            return base
        for field in dataclasses.fields(cls):
            if field.name in data and data[field.name] is not None:
                setattr(base, field.name, data[field.name])
        if base.send_min_seconds > base.send_max_seconds:
            base.send_min_seconds, base.send_max_seconds = (
                base.send_max_seconds,
                base.send_min_seconds,
            )
        if base.pause_min_minutes > base.pause_max_minutes:
            base.pause_min_minutes, base.pause_max_minutes = (
                base.pause_max_minutes,
                base.pause_min_minutes,
            )
        return base


@dataclasses.dataclass
class LimitSettings:
    per_hour: int | None = None
    restart_chromium_hours: int | None = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "LimitSettings":
        base = cls()
        if not data:
            return base
        for field in dataclasses.fields(cls):
            if field.name in data and data[field.name] is not None:
                setattr(base, field.name, data[field.name])
        return base


@dataclasses.dataclass
class LoggingSettings:
    mask_phones: bool = True

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "LoggingSettings":
        base = cls()
        if not data:
            return base
        if "mask_phones" in data and data["mask_phones"] is not None:
            base.mask_phones = bool(data["mask_phones"])
        return base


@dataclasses.dataclass
class OCRSettings:
    enable: bool = False
    language: str = "rus"

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "OCRSettings":
        base = cls()
        if not data:
            return base
        if "enable" in data and data["enable"] is not None:
            base.enable = bool(data["enable"])
        if "language" in data and data["language"]:
            base.language = str(data["language"])
        return base


@dataclasses.dataclass
class AppConfig:
    delays: DelaySettings = dataclasses.field(default_factory=DelaySettings)
    limits: LimitSettings = dataclasses.field(default_factory=LimitSettings)
    logging: LoggingSettings = dataclasses.field(default_factory=LoggingSettings)
    ocr: OCRSettings = dataclasses.field(default_factory=OCRSettings)

    @classmethod
    def load(cls, path: pathlib.Path = CONFIG_PATH) -> "AppConfig":
        if path.exists():
            with path.open("r", encoding="utf-8") as handle:
                raw = yaml.safe_load(handle) or {}
        else:
            raw = {}
        return cls(
            delays=DelaySettings.from_dict(raw.get("delays", {})),
            limits=LimitSettings.from_dict(raw.get("limits", {})),
            logging=LoggingSettings.from_dict(raw.get("logging", {})),
            ocr=OCRSettings.from_dict(raw.get("ocr", {})),
        )


__all__ = ["AppConfig", "DelaySettings", "LimitSettings", "LoggingSettings", "OCRSettings"]
