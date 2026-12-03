"""Plugin data and configuration, shared by the bot and the admin panel."""
from __future__ import annotations

import json
import logging
import os
import tempfile
from pathlib import Path

logger = logging.getLogger("nonebot_plugin_disaster_warning")
logger.setLevel(logging.INFO)
ROOT = Path(__file__).resolve().parents[1]


class StarTools:
    @staticmethod
    def get_data_dir(_plugin=None) -> Path:
        from nonebot import get_driver

        directory = Path(getattr(get_driver().config, "disaster_warning_data_dir", "data/disaster_warning"))
        directory.mkdir(parents=True, exist_ok=True)
        return directory


def defaults(schema):
    return {
        key: defaults(field["items"]) if field.get("type") == "object" and "items" in field
        else field.get("default")
        for key, field in schema.items()
    }


def overlay(data, overrides):
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(data.get(key), dict):
            overlay(data[key], value)
        else:
            data[key] = value


class Settings(dict):
    @classmethod
    def load(cls):
        settings = cls(defaults(json.loads((ROOT / "_conf_schema.json").read_text(encoding="utf-8"))))
        path = StarTools.get_data_dir() / "config.json"
        if path.exists():
            overrides = json.loads(path.read_text(encoding="utf-8-sig"))
            if not isinstance(overrides, dict):
                raise ValueError(f"{path} 必须是 JSON 对象")
            overlay(settings, overrides)
        else:
            settings.save_config()
        return settings

    def save_config(self):
        directory = StarTools.get_data_dir()
        with tempfile.NamedTemporaryFile(dir=directory, delete=False, mode="w", encoding="utf-8") as handle:
            tmp = Path(handle.name)
            try:
                json.dump(self, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            except BaseException:
                handle.close()
                tmp.unlink(missing_ok=True)
                raise
        try:
            tmp.replace(directory / "config.json")
        finally:
            tmp.unlink(missing_ok=True)
