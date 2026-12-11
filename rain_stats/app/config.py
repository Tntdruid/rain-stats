"""Settings come from Home Assistant's /data/options.json, with env vars as fallback for local dev."""
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import List

DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
# The add-on's public config folder (map: addon_config), visible as addon_configs/<slug> over Samba.
# Falls back to DATA_DIR when it isn't mounted, e.g. in local development.
DB_DIR = Path(os.environ.get("DB_DIR") or ("/config" if os.path.isdir("/config") else DATA_DIR))


@dataclass
class Settings:
    rain_entity: str = "sensor.regn"
    rain_day_mm: float = 1.0      # a day with at least this much rain counts as a rain day (DMI uses 1 mm)
    shower_gap_hours: int = 3     # this many dry hours in a row end a shower
    publish_sensors: bool = True  # create sensor.rain_stats_* in Home Assistant
    fire_events: bool = True      # fire rain_stats_record events on new records
    ha_url: str = ""              # http(s) base of Home Assistant's API
    ha_token: str = ""

    @property
    def collector_enabled(self) -> bool:
        return bool(self.ha_url and self.ha_token and self.rain_entity)

    @property
    def ws_url(self) -> str:
        base = self.ha_url.rstrip("/")
        ws = "ws" + base[4:] if base.startswith("http") else base
        # the Supervisor proxies Core's API at /core/api and its websocket at /core/websocket
        return ws + ("/websocket" if base.endswith("/core") else "/api/websocket")

    @property
    def api_url(self) -> str:
        return self.ha_url.rstrip("/") + "/api"

    @property
    def all_entities(self) -> List[str]:
        return [self.rain_entity] if self.rain_entity else []


def parse_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() not in ("0", "false", "no", "nej", "off", "")


def load_settings() -> Settings:
    options = {}
    options_file = DATA_DIR / "options.json"
    if options_file.exists():
        options = json.loads(options_file.read_text(encoding="utf-8"))

    def pick(key, default):
        value = options.get(key)
        if value in (None, ""):
            value = os.environ.get(key.upper())
        return default if value in (None, "") else value

    supervisor_token = os.environ.get("SUPERVISOR_TOKEN", "")
    return Settings(
        rain_entity=str(pick("rain_entity", Settings.rain_entity)).strip(),
        rain_day_mm=float(pick("rain_day_mm", 1.0)),
        shower_gap_hours=max(1, int(float(pick("shower_gap_hours", 3)))),
        publish_sensors=parse_bool(pick("publish_sensors", True)),
        fire_events=parse_bool(pick("fire_events", True)),
        ha_url=("http://supervisor/core" if supervisor_token else os.environ.get("HA_URL", "")).rstrip("/"),
        ha_token=supervisor_token or os.environ.get("HA_TOKEN", ""),
    )
