"""Sends results back to Home Assistant: sensor.rain_stats_* and rain_stats_record events.

Sensors are set through the REST API (POST /api/states/...). Home Assistant forgets such states when it
restarts, so they are sent again every few minutes. Events are fired once per kind and day; what has been
fired is remembered in the database, so a restart doesn't repeat them.
"""
import asyncio
import logging
import time
from datetime import date, timedelta
from typing import List, Optional

import db
import stats
from config import Settings

log = logging.getLogger("publisher")

EVERY = 300
EVENT_TYPE = "rain_stats_record"
MIN_DAYS_FOR_YEAR_RECORD = 30    # "wettest day of the year" means little on 3 January
MIN_DAYS_FOR_ALLTIME = 365
MIN_DAY_RECORD_MM = 5.0
MIN_HOUR_RECORD_MM = 3.0
MIN_SHOWER_RECORD_MM = 10.0
DROUGHT_DAYS = 14                # the first rain day after this many dry days is news


def sensors(s: Settings, now: float) -> List[dict]:
    if not s.rain_entity:
        return []
    d = stats.data(s)
    today = date.fromtimestamp(now)
    out = []

    def add(key, name, state, unit="mm", icon="mdi:weather-rainy", device_class="precipitation", domain="sensor",
            **attrs):
        out.append({"entity_id": f"{domain}.rain_stats_{key}", "state": state, "attributes": {
            k: v for k, v in {"friendly_name": f"Regnstatistik {name}", "unit_of_measurement": unit, "icon": icon,
                              "device_class": device_class,
                              "state_class": "measurement" if domain == "sensor" and state is not None else None,
                              **attrs}.items() if v is not None}})

    def total(start, end):
        return stats.period_between(s, start, end)

    n = stats.now(s, {}, now)
    add("raining", "regner nu", "on" if n["raining"] else "off", unit=None, icon="mdi:weather-pouring",
        device_class="moisture", domain="binary_sensor")
    add("rain_last_hour", "nedbør seneste time", n["last_hour"], icon="mdi:weather-pouring")
    add("rain_24h", "nedbør seneste 24 timer", n["last_24h"], icon="mdi:weather-pouring")
    add("rain_today", "nedbør i dag", n["today"])
    week = total(today - timedelta(days=6), today)
    add("rain_7d", "nedbør seneste 7 dage", week["rain"], rain_days=week["rain_days"])
    days30 = total(today - timedelta(days=29), today)
    add("rain_30d", "nedbør seneste 30 dage", days30["rain"], rain_days=days30["rain_days"])

    month = total(today.replace(day=1), today)
    last_month = total(stats.shift_year(today.replace(day=1), -1), stats.shift_year(today, -1))
    normals = stats.month_normals(d)
    add("rain_month", "nedbør denne måned", month["rain"], rain_days=month["rain_days"],
        same_period_last_year=last_month["rain"], normal_whole_month=normals[today.month - 1])

    year_, idx = stats.season_of(today)
    s_start, s_end = stats.season_bounds(year_, idx)
    season = total(s_start, today)
    seasons = stats.seasons(s)
    archive = {}  # the newest complete season of each kind (the rows are newest first)
    for r in seasons["seasons"]:
        if r["complete"] and r["season"] not in archive:
            archive[r["season"]] = r["rain"]
    add("rain_season", "nedbør denne sæson", season["rain"], icon="mdi:sun-snowflake-variant",
        season=stats.season_name(year_, idx), since=s_start.isoformat(), until=s_end.isoformat(),
        normal_whole_season=seasons["normal"][idx], rain_days=season["rain_days"],
        **{f"last_{k}": v for k, v in archive.items()})

    year = total(date(today.year, 1, 1), today)
    last_year = total(date(today.year - 1, 1, 1), stats.shift_year(today, -1))
    normal = stats.normal_to_date(s, today)
    first = d.first
    full_year = first is not None and first <= date(today.year, 1, 1)
    months_ = {}
    for m in range(today.month):
        start = date(today.year, m + 1, 1)
        end = (start + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        months_[stats.MONTHS[m]] = total(start, min(end, today))["rain"]
    deviation = round((year["rain"] - normal) / normal * 100) if normal and year["rain"] is not None and full_year \
        else None
    add("rain_year", "nedbør i år", year["rain"], rain_days=year["rain_days"],
        same_period_last_year=last_year["rain"], normal_to_date=normal if full_year else None,
        deviation_percent=deviation, **months_)
    add("rain_year_deviation", "nedbør i år mod normalt", deviation, unit="%", icon="mdi:scale-balance",
        device_class=None, normal_to_date=normal if full_year else None,
        description="Årets nedbør indtil nu i forhold til dit gennemsnit for samme dato")

    known = [x for x in d.days if x["rain"] is not None and x["d"] <= today]
    last_wet = next((x for x in reversed(known) if x["rain"] >= s.rain_day_mm), None)
    add("days_since_rain", "dage siden regn", (today - last_wet["d"]).days if last_wet else None, unit="dage",
        icon="mdi:weather-sunny", device_class=None, last_rain_day=last_wet["date"] if last_wet else None,
        threshold_mm=s.rain_day_mm)
    add("hours_since_rain", "timer siden regn", round((now - n["last_rain"]) / 3600, 1) if n["last_rain"] else None,
        unit="h", icon="mdi:timer-sand", device_class="duration",
        last_rain=stats.fmt_hour(n["last_rain"]) if n["last_rain"] else None)

    last = next((sh for sh in reversed(d.showers) if sh["mm"] >= stats.MIN_SHOWER_MM), None)
    j = n["shower"] or (stats.shower_json(last) if last else None)  # a shower going on counts, however small
    add("last_shower", "seneste byge", j["mm"] if j else None, icon="mdi:weather-lightning-rainy",
        **({"start": j["start"], "end": j["end"], "hours": j["hours"], "peak_mm_per_hour": j["peak"],
            "ongoing": bool(n["shower"])} if j else {}))
    return out


# --- records ---------------------------------------------------------------------------------------

def records_today(s: Settings, today: date) -> List[dict]:
    """New records set today. Only the biggest of each kind: an all-time record is also a year record."""
    d = stats.data(s)
    i = d.index.get(today)
    if i is None:
        return []
    x = d.days[i]
    earlier = d.days[:i]
    this_year = [e for e in earlier if e["d"].year == today.year]
    out = []

    def check(kind, value, key, unit, text_year, text_all, minimum):
        if value is None or value < minimum:
            return
        for scope, rows, need, text in (("alltime", earlier, MIN_DAYS_FOR_ALLTIME, text_all),
                                        ("year", this_year, MIN_DAYS_FOR_YEAR_RECORD, text_year)):
            rows = [e for e in rows if e[key] is not None]
            if len(rows) < need:
                continue
            prev = max(rows, key=lambda e: e[key])
            if value > prev[key]:
                out.append({"kind": f"{scope}_{kind}", "value": round(value, 1), "unit": unit, "date": today.isoformat(),
                            "previous": {"value": round(prev[key], 1), "date": prev["date"]},
                            "text": text.format(v=stats.fmt_num(value), p=stats.fmt_num(prev[key]))})
                return

    check("wettest_day", x["rain"], "rain", "mm", "Årets vådeste dag: {v} mm (før {p} mm)",
          "Vådeste dag i målingerne: {v} mm (før {p} mm)", MIN_DAY_RECORD_MM)
    check("wettest_hour", x["peak"], "peak", "mm", "Årets kraftigste regn: {v} mm på en time (før {p} mm)",
          "Kraftigste regn i målingerne: {v} mm på en time (før {p} mm)", MIN_HOUR_RECORD_MM)

    shs = [sh for sh in d.showers if sh["mm"] >= stats.MIN_SHOWER_MM]
    todays = [sh for sh in shs if stats.local_dt(sh["start"]).date() == today]
    before = [sh for sh in shs if stats.local_dt(sh["start"]).date() < today]
    if todays and len(earlier) >= MIN_DAYS_FOR_ALLTIME and before:
        big, prev = max(todays, key=lambda sh: sh["mm"]), max(before, key=lambda sh: sh["mm"])
        if big["mm"] >= MIN_SHOWER_RECORD_MM and big["mm"] > prev["mm"]:
            out.append({"kind": "alltime_biggest_shower", "value": round(big["mm"], 1), "unit": "mm",
                        "date": today.isoformat(),
                        "previous": {"value": round(prev["mm"], 1), "date": stats.shower_json(prev)["date"]},
                        "text": f"Største byge i målingerne: {stats.fmt_num(big['mm'])} mm "
                                f"(før {stats.fmt_num(prev['mm'])} mm)"})

    if x["rain"] is not None and x["rain"] >= s.rain_day_mm:
        dry = stats.streak(earlier, lambda e: e["rain"] is not None and e["rain"] < s.rain_day_mm)["current"]
        if dry >= DROUGHT_DAYS:
            out.append({"kind": "rain_after_drought", "value": round(x["rain"], 1), "unit": "mm",
                        "date": today.isoformat(), "previous": None, "dry_days": dry,
                        "text": f"Endelig regn: {stats.fmt_num(x['rain'])} mm efter {dry} tørre dage"})
    return out


def event_key(e: dict) -> str:
    return f"event:{e['kind']}:{e['date']}"


def new_events(s: Settings, today: date) -> List[dict]:
    """Records not fired before."""
    return [e for e in records_today(s, today) if db.get_meta(event_key(e)) is None]


class Publisher:
    def __init__(self, settings: Settings, client=None):
        self.settings = settings
        self.client = client
        self.last_error: Optional[str] = None
        self.last_publish: Optional[float] = None

    async def run(self) -> None:
        import httpx

        headers = {"Authorization": f"Bearer {self.settings.ha_token}"}
        async with httpx.AsyncClient(base_url=self.settings.api_url, headers=headers, timeout=20) as client:
            self.client = client
            await asyncio.sleep(60)  # let the collector catch up first
            while True:
                try:
                    await self.publish_once(time.time())
                    self.last_error = None
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    self.last_error = str(e) or type(e).__name__
                    log.warning("could not update Home Assistant: %s", self.last_error)
                await asyncio.sleep(EVERY)

    async def publish_once(self, now: float) -> None:
        if self.settings.publish_sensors:
            for sensor in sensors(self.settings, now):
                state = "unknown" if sensor["state"] is None else sensor["state"]
                r = await self.client.post(f"/states/{sensor['entity_id']}",
                                           json={"state": state, "attributes": sensor["attributes"]})
                r.raise_for_status()
        if self.settings.fire_events:
            for event in new_events(self.settings, date.fromtimestamp(now)):
                r = await self.client.post(f"/events/{EVENT_TYPE}", json=event)
                r.raise_for_status()
                db.set_meta(event_key(event), event["value"])  # only once Home Assistant has it
                log.info("record: %s", event["text"])
        self.last_publish = now
