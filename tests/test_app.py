"""Checks that run on every push, so a broken version never reaches Home Assistant's store.

Home Assistant is replaced by a small fake that answers like the real websocket API.
"""
import asyncio
import json
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

import collector
import db
import ha
import main
import publisher
import stats
import wrapped
from config import Settings, load_settings


@pytest.fixture(scope="module")
def client():
    with TestClient(main.app) as c:
        yield c


TODAY = date.today()
ENDPOINTS = [
    "meta", "now", "latest", "summary", "timeline?bucket=day", "timeline?bucket=week", "timeline?bucket=month",
    "hours", "showers", "records", "insights", "cumulative", "calendar", f"calendar?year={TODAY.year - 1}", "months",
    "seasons", "years", "sensors", "wrapped", f"wrapped?year={TODAY.year - 1}", f"wrapped?year={TODAY.year - 2}",
    f"day?date={TODAY - timedelta(days=1)}", f"day?date={TODAY - timedelta(days=200)}", "export.csv",
]


@pytest.mark.parametrize("path", ENDPOINTS)
def test_endpoint_answers(client, path):
    r = client.get(f"/api/{path}")
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("days", [1, 7, 30, 365, 5000])
def test_every_range_works(client, days):
    start = TODAY - timedelta(days=days - 1)
    for path in ("summary", "insights", "records", "hours", "showers", "timeline?bucket=week"):
        sep = "&" if "?" in path else "?"
        assert client.get(f"/api/{path}{sep}start={start}&end={TODAY}").status_code == 200, path


def test_range_before_any_data_is_empty_not_an_error(client):
    r = client.get("/api/summary?start=1990-01-01&end=1990-12-31").json()
    assert r["rain"] is None and r["showers"] == 0 and r["previous"]["days"] == 0
    assert client.get("/api/wrapped?year=1990").json()["known_days"] == 0


def test_bad_dates_are_rejected(client):
    assert client.get("/api/summary?start=igaar").status_code == 422
    assert client.get(f"/api/summary?start={TODAY}&end={TODAY - timedelta(days=3)}").status_code == 422


def test_page_and_assets(client):
    assert "Regnstatistik" in client.get("/").text
    for path in ("app.js", "style.css", "logo.svg"):
        assert client.get(f"/static/{path}").status_code == 200


def test_unknown_day_is_404(client):
    assert client.get("/api/day?date=1990-01-01").status_code == 404


def test_csv_export_opens_in_danish_excel(client):
    text = client.get(f"/api/export.csv?start={TODAY - timedelta(days=6)}").text
    lines = text.strip().splitlines()
    assert lines[0] == "﻿dato;nedbør mm;timer med regn;mest på en time mm"
    assert len(lines) == 8 and "." not in lines[1].split(";", 1)[1]


def test_years_keep_monthly_values_next_to_the_totals(client):
    y = client.get("/api/years").json()
    for year in y["years"]:
        assert len(year["month_rain"]) == 12
        assert abs(sum(v or 0 for v in year["month_rain"]) - year["rain"]) < 1
    assert y["normal"]["years"] >= 1 and all(v is not None for v in y["normal"]["rain"])


def test_summary_counts_add_up(client):
    s = client.get(f"/api/summary?start={TODAY - timedelta(days=364)}").json()
    assert s["rain_days"] + s["dry_days"] == s["known_days"] == 365
    assert s["wettest"] >= s["peak"] > 0
    assert sum(c["hours"] for c in s["classes"]) == s["wet_hours"]
    assert abs(sum(c["share"] for c in s["classes"]) - 100) < 0.5
    t = client.get(f"/api/timeline?start={TODAY - timedelta(days=364)}&bucket=month").json()
    assert abs(t["cumulative"][-1] - s["rain"]) < 1


def test_day_page_has_hours_ten_minutes_and_earlier_years(client):
    d = client.get(f"/api/day?date={TODAY - timedelta(days=1)}").json()
    assert len(d["rain"]) == 24 and len(d["cumulative"]) == 24
    assert abs(d["cumulative"][-1] - (d["summary"]["rain"] or 0)) < 0.2
    assert d["same_day"], "the demo has earlier years for the same date"
    if d["summary"]["rain"]:
        assert d["fine"] and len(d["fine"]) == 144, "the demo has raw readings for the last three days"
        assert abs(sum(d["fine"]) - d["summary"]["rain"]) < 0.3


def test_seasons_cover_the_year_and_winter_spans_new_year(client):
    s = client.get("/api/seasons").json()
    assert s["names"] == ["vinter", "forår", "sommer", "efterår"]
    winter = next(r for r in s["seasons"] if r["index"] == 0 and r["complete"])
    assert winter["start"].endswith("-12-01") and winter["end"][5:7] == "02"
    assert winter["name"] == f"vinter {winter['year']}/{str(winter['year'] + 1)[2:]}"


def test_cumulative_years_end_with_the_years_total(client):
    c = client.get("/api/cumulative").json()
    y = {x["year"]: x for x in client.get("/api/years").json()["years"]}
    assert len(c["labels"]) == 365 and c["normal"] and c["normal_years"] >= 1
    for curve in c["years"]:
        last = [v for v in curve["values"] if v is not None][-1]
        assert abs(last - y[curve["year"]]["rain"]) < 1


# --- rain ------------------------------------------------------------------------------------------

def test_rain_today_sensor_reset_at_midnight_is_not_negative_rain():
    rows = [(0, 0.0), (1, 2.0), (2, 5.0), (3, 0.0), (4, 1.0)]
    assert stats.rain_increments(rows) == [(0, 0.0), (1, 2.0), (2, 3.0), (3, 0.0), (4, 1.0)]


def test_rain_counter_that_only_grows():
    rows = [(0, 100.0), (1, 100.0), (2, 102.5), (3, 103.0)]
    assert [mm for _, mm in stats.rain_increments(rows)] == [0.0, 0.0, 2.5, 0.5]


def test_rain_reset_with_new_rain_in_the_same_hour_counts_the_new_rain():
    assert stats.rain_increments([(0, 5.0), (1, 0.6)])[1] == (1, 0.6)


def test_tiny_drops_are_noise_not_resets():
    assert [mm for _, mm in stats.rain_increments([(0, 4.0), (1, 3.98), (2, 4.2)])] == [0.0, 0.0, pytest.approx(0.22)]


def test_showers_end_after_the_dry_gap():
    h = 3600
    hours = [(0, 1.0), (h, 2.0), (2 * h, 0.0), (3 * h, 0.0), (4 * h, 0.5),  # two dry hours: same shower
             (8 * h, 3.0), (20 * h, 0.05)]                                     # three dry hours: a new one; drizzle
    showers = stats.find_showers(hours, 3)
    assert [(s["start"], s["last"], round(s["mm"], 1), s["peak"], s["wet_hours"]) for s in showers] == [
        (0, 4 * h, 3.5, 2.0, 3), (8 * h, 8 * h, 3.0, 3.0, 1)]
    assert len(stats.find_showers(hours, 1)) == 3


def test_streak():
    days = [{"date": str(i), "v": v} for i, v in enumerate([1, 1, 0, 1, 1, 1, 0, 1])]
    s = stats.streak(days, lambda d: d["v"] == 1)
    assert (s["length"], s["start"], s["end"], s["current"]) == (3, "3", "5", 1)


def test_wettest_window():
    days = [{"date": str(i), "rain": v} for i, v in enumerate([1, 0, 5, None, 5, 0, 0, 9])]
    assert stats.wettest_window(days, 3) == {"mm": 10.0, "start": "2", "end": "4"}


@pytest.mark.parametrize("day, season", [
    (date(2025, 12, 1), (2025, 0)), (date(2026, 2, 28), (2025, 0)), (date(2026, 3, 1), (2026, 1)),
    (date(2026, 8, 31), (2026, 2)), (date(2026, 11, 30), (2026, 3)),
])
def test_season_of(day, season):
    assert stats.season_of(day) == season
    start, end = stats.season_bounds(*season)
    assert start <= day <= end


def test_day_of_year_has_365_slots_in_leap_years():
    assert stats.day_of_year(date(2024, 2, 29)) == stats.day_of_year(date(2024, 2, 28)) == 58
    assert stats.day_of_year(date(2024, 12, 31)) == stats.day_of_year(date(2025, 12, 31)) == 364


def test_rain_day_follows_local_midnight_and_unknown_days_stay_unknown():
    """A 'rain today' sensor in hourly rows: each local day gets what fell that day."""
    rain = "sensor.test_day_rain"
    midnight = int(datetime.combine(date(2020, 6, 1), datetime.min.time()).timestamp())
    rows = []
    for h in list(range(48)) + list(range(72, 96)):  # 3 June is missing: the sensor was away
        value = (0.0 if h < 10 else 3.0) if h < 24 else (1.5 if h >= 30 else 0.0) if h < 48 else 0.0
        rows.append((midnight + h * 3600, value, value, value))
    db.add_hourly(rain, rows)
    d = stats.Data(Settings(rain_entity=rain))
    assert [(x["date"], x["rain"]) for x in d.days] == [("2020-06-01", 3.0), ("2020-06-02", 1.5),
                                                       ("2020-06-03", None), ("2020-06-04", 0.0)]
    assert d.days[0]["peak"] == 3.0 and d.days[0]["peak_hour"] == 10 and d.days[0]["wet_hours"] == 1


# --- sensors, events and the year's rain -----------------------------------------------------------

def test_sensors_for_home_assistant(client):
    s = {x["entity_id"]: x for x in client.get("/api/sensors").json()}
    for key in ("rain_last_hour", "rain_24h", "rain_today", "rain_7d", "rain_30d", "rain_month", "rain_season",
                "rain_year", "rain_year_deviation", "days_since_rain", "hours_since_rain", "last_shower"):
        assert f"sensor.rain_stats_{key}" in s, key
    assert s["binary_sensor.rain_stats_raining"]["state"] in ("on", "off")
    year = s["sensor.rain_stats_rain_year"]
    assert year["attributes"]["unit_of_measurement"] == "mm" and year["attributes"]["state_class"] == "measurement"
    months = [year["attributes"].get(m) for m in stats.MONTHS[:TODAY.month]]
    assert abs(sum(v or 0 for v in months) - year["state"]) < 1
    assert s["sensor.rain_stats_rain_24h"]["state"] >= s["sensor.rain_stats_rain_last_hour"]["state"]
    assert s["sensor.rain_stats_rain_30d"]["state"] >= s["sensor.rain_stats_rain_7d"]["state"]
    assert "season" in s["sensor.rain_stats_rain_season"]["attributes"]


def test_no_sensors_without_a_rain_entity():
    assert publisher.sensors(Settings(rain_entity=""), datetime.now().timestamp()) == []


def make_days(e: str, start: date, values: list) -> Settings:
    midnight = int(datetime.combine(start, datetime.min.time()).timestamp())
    rows, counter = [], 0.0
    for i, v in enumerate(values):
        for h in range(24):
            counter += v if h == 12 else 0.0
            rows.append((midnight + (i * 24 + h) * 3600, counter, counter, counter))
    db.add_hourly(e, rows)
    return Settings(rain_entity=e)


def test_record_events_wettest_day_and_rain_after_drought():
    today = date(2021, 6, 30)
    values = [2.0 if i % 3 == 0 else 0.0 for i in range(400)] + [0.0] * 20 + [30.0]
    s = make_days("sensor.test_events", today - timedelta(days=len(values) - 1), values)
    kinds = {e["kind"]: e for e in publisher.records_today(s, today)}
    assert "alltime_wettest_day" in kinds and "year_wettest_day" not in kinds  # only the biggest of each kind
    assert kinds["alltime_wettest_day"]["previous"]["value"] == 2.0
    assert "alltime_wettest_hour" in kinds
    assert kinds["rain_after_drought"]["dry_days"] == 20
    assert "efter 20 tørre dage" in kinds["rain_after_drought"]["text"]


def test_record_events_are_fired_once():
    today = date(2021, 6, 30)
    s = Settings(rain_entity="sensor.test_events")
    fired = []

    class FakeClient:
        async def post(self, path, json):
            fired.append((path, json))

            class R:
                def raise_for_status(self):
                    pass
            return R()

    pub = publisher.Publisher(Settings(rain_entity=s.rain_entity, publish_sensors=False), FakeClient())
    first = publisher.new_events(s, today)
    assert first
    for e in first:
        db.set_meta(publisher.event_key(e), e["value"])
    assert publisher.new_events(s, today) == []
    asyncio.run(pub.publish_once(datetime.combine(today, datetime.min.time()).timestamp() + 13 * 3600))
    assert fired == []


def test_the_years_rain(client):
    w = client.get(f"/api/wrapped?year={TODAY.year - 1}").json()
    assert w["complete"] and w["known_days"] in (365, 366) and len(w["stripes"]) == w["days"]
    assert w["persona"]["title"] and w["months"]["wettest"]["value"] >= w["months"]["driest"]["value"]
    assert [x["season"] for x in w["seasons"]] == ["vinter", "forår", "sommer", "efterår", "vinter"]
    assert abs(sum(v or 0 for v in w["month_rain"]) - w["rain"]) < 1
    assert w["biggest_shower"]["mm"] >= w["peak"]


def test_persona():
    assert wrapped.persona(30, 5, None)["title"] == "Et vådt år"
    assert wrapped.persona(-30, 25, None)["title"].startswith("Et tørt år")
    assert wrapped.persona(None, 0, None)["title"] == "Årets regn"


# --- storage ---------------------------------------------------------------------------------------

def test_recorder_hours_win_over_samples():
    e = "sensor.test_precedence"
    hour = 3600 * 1000
    db.add_samples(e, [(hour + 60, 10.0), (hour + 120, 12.0)])
    assert db.query("SELECT mean, source FROM hourly WHERE entity=?", (e,)) == [{"mean": 11.0, "source": "samples"}]
    db.add_hourly(e, [(hour, 11.5, 9.0, 13.0)])
    db.add_samples(e, [(hour + 180, 20.0)])  # a late sample must not overwrite the recorder's summary
    assert db.query("SELECT mean, max, source FROM hourly WHERE entity=?", (e,)) == [
        {"mean": 11.5, "max": 13.0, "source": "recorder"}]


def test_duplicate_samples_are_ignored():
    e = "sensor.test_dupe"
    assert db.add_samples(e, [(1000.0, 1.0)]) == 1
    assert db.add_samples(e, [(1000.0, 1.0)]) == 0


# --- Home Assistant messages -----------------------------------------------------------------------

def test_parse_statistics_handles_milliseconds_iso_and_total_sensors():
    rows = ha.parse_statistics([
        {"start": 1700000000000, "mean": 5.0, "min": 4.0, "max": 6.0},
        {"start": "2023-11-14T23:00:00+00:00", "state": 2.5},
        {"start": 1700007200.0, "mean": None, "min": None, "max": None, "state": None},
    ])
    assert rows[0] == (1699999200, 5.0, 4.0, 6.0)
    assert rows[1] == (1700002800, 2.5, 2.5, 2.5)
    assert rows[2][1:] == (None, None, None)  # dropped by db.add_hourly


def test_parse_history_skips_unavailable():
    items = [{"s": "4.2", "lu": 1700000000.5}, {"s": "unavailable", "lu": 1700000060}, {"s": "4.4", "lc": 1700000120}]
    assert ha.parse_history(items) == [(1700000000.5, 4.2), (1700000120.0, 4.4)]


def test_parse_entities_event():
    first = ha.parse_entities_event({"a": {"sensor.t": {"s": "3.1", "a": {"unit_of_measurement": "°C"}, "lc": 1.0}}}, 99)
    assert first[0]["value"] == 3.1 and first[0]["attributes"]["unit_of_measurement"] == "°C" and first[0]["ts"] == 1.0
    change = ha.parse_entities_event({"c": {"sensor.t": {"+": {"s": "3.3", "lc": 2.0}}}}, 99)
    assert change[0]["value"] == 3.3 and change[0]["ts"] == 2.0
    assert ha.parse_entities_event({"c": {"sensor.t": {"+": {"a": {"x": 1}}}}}, 99) == []
    assert ha.parse_entities_event({"c": {"sensor.t": {"+": {"s": "unknown"}}}}, 99)[0]["value"] is None


@pytest.mark.parametrize("url, expected", [
    ("http://supervisor/core", "ws://supervisor/core/websocket"),
    ("http://homeassistant.local:8123", "ws://homeassistant.local:8123/api/websocket"),
    ("https://ha.example.org", "wss://ha.example.org/api/websocket"),
])
def test_websocket_url(url, expected):
    assert Settings(ha_url=url, ha_token="x").ws_url == expected


def test_settings_from_options_and_supervisor(monkeypatch, tmp_path):
    (tmp_path / "options.json").write_text(json.dumps({"rain_entity": "", "rain_day_mm": 0.5,
                                                       "shower_gap_hours": 2}), encoding="utf-8")
    monkeypatch.setattr("config.DATA_DIR", tmp_path)
    monkeypatch.setenv("SUPERVISOR_TOKEN", "tok")
    s = load_settings()
    assert (s.rain_entity, s.rain_day_mm, s.shower_gap_hours) == ("sensor.regn", 0.5, 2)
    assert s.ha_url == "http://supervisor/core" and s.ha_token == "tok" and s.collector_enabled


# --- the collector against a fake Home Assistant ---------------------------------------------------

class FakeHA:
    def __init__(self, stats_rows, history_rows):
        self.stats_rows, self.history_rows, self.calls = stats_rows, history_rows, []

    async def statistics(self, entities, start):
        self.calls.append(("statistics", entities[0], start))
        return {entities[0]: self.stats_rows}

    async def history(self, entities, start):
        self.calls.append(("history", entities[0], start))
        return {entities[0]: self.history_rows}


def test_collector_backfills_and_follows_live_values():
    s = Settings(rain_entity="sensor.test_live", ha_url="http://x", ha_token="t")
    c = collector.Collector(s)
    now = int(datetime.now().timestamp()) // 3600 * 3600
    fake = FakeHA([{"start": (now - 7200) * 1000, "state": 3.0}], [{"s": "3.5", "lu": now - 600}])
    asyncio.run(c.sync(fake))
    assert db.last_recorder_hour("sensor.test_live") == now - 7200
    assert db.last_sample_ts("sensor.test_live") == now - 600

    asyncio.run(c.sync(fake))  # the next sync only asks for what is new
    assert fake.calls[-2] == ("statistics", "sensor.test_live", now - 3600)
    assert fake.calls[-1] == ("history", "sensor.test_live", now - 600)

    c.on_event({"a": {"sensor.test_live": {"s": "4.1", "lc": now - 30, "a": {"unit_of_measurement": "mm",
                                                                              "friendly_name": "Regn"}}}})
    assert c.state.current["sensor.test_live"]["value"] == 4.1
    assert db.get_meta("name:sensor.test_live") == "Regn"
    n = stats.now(s, c.state.current, now)
    assert n["sensor"]["value"] == 4.1 and n["sensor"]["name"] == "Regn"


def test_websocket_client_against_a_fake_home_assistant():
    import websockets

    async def fake_ha(ws):
        await ws.send(json.dumps({"type": "auth_required"}))
        auth = json.loads(await ws.recv())
        if auth.get("access_token") != "secret":
            await ws.send(json.dumps({"type": "auth_invalid", "message": "Invalid access token"}))
            return
        await ws.send(json.dumps({"type": "auth_ok"}))
        async for raw in ws:
            msg = json.loads(raw)
            if msg["type"] == "recorder/statistics_during_period":
                await ws.send(json.dumps({"id": msg["id"], "type": "result", "success": True,
                                          "result": {msg["statistic_ids"][0]: [{"start": 3600000, "mean": 1.0}]}}))
            elif msg["type"] == "subscribe_entities":
                await ws.send(json.dumps({"id": msg["id"], "type": "result", "success": True, "result": None}))
                await ws.send(json.dumps({"id": msg["id"], "type": "event", "event": {"a": {"sensor.x": {"s": "2"}}}}))
            else:
                await ws.send(json.dumps({"id": msg["id"], "type": "result", "success": False,
                                          "error": {"code": "unknown_command", "message": "Unknown command."}}))

    async def run():
        async with websockets.serve(fake_ha, "127.0.0.1", 0) as server:
            url = f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}"
            bad = ha.HAClient(url, "wrong")
            with pytest.raises(ha.HAError, match="afviste"):
                await bad.connect()
            await bad.close()

            client = ha.HAClient(url, "secret")
            await client.connect()
            assert (await client.statistics(["sensor.x"], 0)) == {"sensor.x": [{"start": 3600000, "mean": 1.0}]}
            with pytest.raises(ha.HAError, match="unknown_command"):
                await client.call({"type": "nope"})
            events = []
            await client.subscribe({"type": "subscribe_entities", "entity_ids": ["sensor.x"]}, events.append)
            for _ in range(50):
                if events:
                    break
                await asyncio.sleep(0.02)
            assert events == [{"a": {"sensor.x": {"s": "2"}}}]
            await client.close()

    asyncio.run(run())


# --- the add-on configuration ----------------------------------------------------------------------

def test_every_user_can_open_the_panel():
    """Without panel_admin: false, Home Assistant only shows the panel to administrators."""
    from pathlib import Path

    config = (Path(__file__).resolve().parent.parent / "rain_stats" / "config.yaml").read_text(encoding="utf-8")
    assert "\npanel_admin: false\n" in config and "\n  rain_entity: sensor.regn\n" in config
