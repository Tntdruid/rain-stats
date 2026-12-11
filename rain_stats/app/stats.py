"""Rain statistics built from the hourly rows of one rain sensor.

Everything is grouped by local date (the add-on runs in Home Assistant's time zone). Rain is counted from
how much the sensor rises: a drop means it was reset (a "rain today" sensor at midnight), so both daily
sensors and ever-growing counters work.

A shower is a run of wet hours (at least 0.1 mm) with fewer than `shower_gap_hours` dry hours in between.
Seasons are the meteorological ones: spring is March-May, and winter (December-February) belongs to the
year it starts in.
"""
import csv
import io
import threading
from datetime import date, datetime, timedelta
from typing import Callable, Dict, List, Optional

import db
from config import Settings

RESET_TOLERANCE = 0.05  # mm; smaller drops are sensor noise, not a reset
WET_MM = 0.1            # an hour with at least this much rain is a wet hour
MIN_SHOWER_MM = 0.5     # smaller showers are drizzle and not listed
# rain intensity per hour, the usual classes (WMO): light, moderate, heavy, violent
CLASSES = [("let", "Let", 0.1, 2.5), ("moderat", "Moderat", 2.5, 10.0), ("kraftig", "Kraftig", 10.0, 50.0),
           ("voldsom", "Voldsom", 50.0, None)]
HEAVY_MM = 10.0
MONTHS = ["januar", "februar", "marts", "april", "maj", "juni", "juli", "august", "september", "oktober",
          "november", "december"]
SEASONS = ["vinter", "forår", "sommer", "efterår"]

_lock = threading.Lock()
_cache: dict = {"key": None, "data": None}


def local_dt(ts: float) -> datetime:
    return datetime.fromtimestamp(ts)


def r1(v: Optional[float]) -> Optional[float]:
    return None if v is None else round(v, 1)


def avg(values) -> Optional[float]:
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def fmt_hour(ts: float) -> str:
    return local_dt(ts).strftime("%Y-%m-%dT%H:%M")


def rain_increments(rows) -> list:
    """(time, sensor value) -> (time, mm fallen since the previous value). The first value is the baseline."""
    out, prev = [], None
    for ts, value in rows:
        if value is None:
            continue
        if prev is None:
            inc = 0.0
        elif value < prev - RESET_TOLERANCE:
            inc = value  # reset: everything since then is new rain
        else:
            inc = max(0.0, value - prev)
        out.append((ts, inc))
        prev = value
    return out


# --- seasons -----------------------------------------------------------------------------------------

def season_of(d: date) -> tuple:
    """(year, index) where index 0 is winter; December belongs to the winter of the next months."""
    if d.month == 12:
        return d.year, 0
    if d.month <= 2:
        return d.year - 1, 0
    return d.year, (d.month - 3) // 3 + 1


def season_bounds(year: int, index: int) -> tuple:
    if index == 0:
        end = date(year + 1, 3, 1) - timedelta(days=1)
        return date(year, 12, 1), end
    start = date(year, 3 * index, 1)
    end = date(year, 3 * index + 3, 1) - timedelta(days=1)
    return start, end


def season_name(year: int, index: int) -> str:
    return f"vinter {year}/{str(year + 1)[2:]}" if index == 0 else f"{SEASONS[index]} {year}"


# --- the data ----------------------------------------------------------------------------------------

def find_showers(hours: list, gap_hours: int) -> List[dict]:
    """Group wet hours into showers. Hours missing from the data count as dry."""
    out, cur = [], None
    for hour, mm in hours:
        if mm < WET_MM:
            continue
        if cur and hour - cur["last"] < (gap_hours + 1) * 3600:
            cur["mm"] += mm
            cur["wet_hours"] += 1
            if mm > cur["peak"]:
                cur["peak"], cur["peak_at"] = mm, hour
            cur["last"] = hour
        else:
            cur = {"start": hour, "last": hour, "mm": mm, "peak": mm, "peak_at": hour, "wet_hours": 1}
            out.append(cur)
    return out


def shower_json(sh: dict) -> dict:
    end = sh["last"] + 3600
    return {"date": local_dt(sh["start"]).date().isoformat(), "start": fmt_hour(sh["start"]), "end": fmt_hour(end),
            "hours": int((end - sh["start"]) // 3600), "wet_hours": sh["wet_hours"], "mm": r1(sh["mm"]),
            "peak": r1(sh["peak"]), "peak_at": fmt_hour(sh["peak_at"])}


class Data:
    """All hours, days and showers, computed once per database change."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.hours: List[tuple] = []  # (hour, mm that hour)
        raw: Dict[date, dict] = {}
        if settings.rain_entity:
            rows = db.query("SELECT hour, mean, max FROM hourly WHERE entity=? ORDER BY hour", (settings.rain_entity,))
            self.hours = rain_increments([(r["hour"], r["max"] if r["max"] is not None else r["mean"]) for r in rows])
        for hour, mm in self.hours:
            dt = local_dt(hour)
            x = raw.setdefault(dt.date(), {"rain": 0.0, "hourly": [0.0] * 24})
            x["rain"] += mm
            x["hourly"][dt.hour] += mm

        self.days: List[dict] = []
        if raw:
            d, last = min(raw), max(raw)
            while d <= last:
                x = raw.get(d)
                hourly = x["hourly"] if x else None
                peak = max(hourly) if hourly else None
                self.days.append({
                    "date": d.isoformat(), "d": d,
                    "rain": x["rain"] if x else None,  # None: the sensor sent nothing that day
                    "hourly": hourly,
                    "wet_hours": sum(1 for v in hourly if v >= WET_MM) if hourly else None,
                    "peak": peak,
                    "peak_hour": hourly.index(peak) if hourly and peak else None,
                })
                d += timedelta(days=1)
        self.index = {x["d"]: i for i, x in enumerate(self.days)}
        self.showers = find_showers(self.hours, settings.shower_gap_hours)

    @property
    def first(self) -> Optional[date]:
        return self.days[0]["d"] if self.days else None

    def between(self, start: date, end: date) -> List[dict]:
        if not self.days:
            return []
        # the days are continuous from the first to the last, so the position is the distance from the first
        lo = max(0, (start - self.first).days)
        hi = min(len(self.days) - 1, (end - self.first).days)
        return self.days[lo:hi + 1] if lo <= hi else []

    def showers_between(self, start: date, end: date) -> List[dict]:
        return [sh for sh in self.showers
                if start <= local_dt(sh["start"]).date() <= end and sh["mm"] >= MIN_SHOWER_MM]


def data(settings: Settings) -> Data:
    key = (db.version, settings.rain_entity, settings.shower_gap_hours, date.today())
    with _lock:
        if _cache["key"] != key:
            _cache["data"], _cache["key"] = Data(settings), key
        return _cache["data"]


# --- periods ---------------------------------------------------------------------------------------

def classes(days: List[dict]) -> List[dict]:
    """Wet hours and rain per intensity class."""
    hours = [v for d in days if d["hourly"] for v in d["hourly"] if v >= WET_MM]
    total = sum(hours)
    out = []
    for key, label, lo, hi in CLASSES:
        vals = [v for v in hours if v >= lo and (hi is None or v < hi)]
        out.append({"key": key, "label": label, "from": lo, "to": hi, "hours": len(vals), "mm": r1(sum(vals)),
                    "share": round(100 * sum(vals) / total, 1) if total else 0})
    return out


def period(days: List[dict], showers: List[dict], s: Settings) -> dict:
    known = [d for d in days if d["rain"] is not None]
    wet = max(known, key=lambda d: d["rain"], default=None)
    peak = max((d for d in known if d["peak"]), key=lambda d: d["peak"], default=None)
    rain_days = [d for d in known if d["rain"] >= s.rain_day_mm]
    total = sum(d["rain"] for d in known) if known else None
    biggest = max(showers, key=lambda sh: sh["mm"], default=None)
    return {
        "days": len(days),
        "known_days": len(known),
        "rain": r1(total),
        "rain_days": len(rain_days),
        "dry_days": len(known) - len(rain_days),
        "wet_days": sum(1 for d in known if d["rain"] >= WET_MM),
        "heavy_days": sum(1 for d in known if d["rain"] >= 10),
        "per_rain_day": r1(sum(d["rain"] for d in rain_days) / len(rain_days)) if rain_days else None,
        "wettest": r1(wet["rain"]) if wet and wet["rain"] > 0 else None,
        "wettest_date": wet["date"] if wet and wet["rain"] > 0 else None,
        "wet_hours": sum(d["wet_hours"] for d in known),
        "heavy_hours": sum(1 for d in known for v in d["hourly"] if v >= HEAVY_MM),
        "peak": r1(peak["peak"]) if peak else None,
        "peak_at": f"{peak['date']}T{peak['peak_hour']:02d}:00" if peak else None,
        "showers": len(showers),
        "biggest_shower": shower_json(biggest) if biggest else None,
    }


def shift_year(d: date, years: int) -> date:
    try:
        return d.replace(year=d.year + years)
    except ValueError:  # 29 February
        return d.replace(year=d.year + years, day=28)


def period_between(s: Settings, start: date, end: date) -> dict:
    d = data(s)
    return period(d.between(start, end), d.showers_between(start, end), s)


def summary(s: Settings, start: date, end: date) -> dict:
    d = data(s)
    length = (end - start).days + 1
    prev_end = start - timedelta(days=1)
    cur = period_between(s, start, end)
    prev = period_between(s, prev_end - timedelta(days=length - 1), prev_end)
    last_year = period_between(s, shift_year(start, -1), shift_year(end, -1))
    return {"start": start.isoformat(), "end": end.isoformat(), **cur, "classes": classes(d.between(start, end)),
            "previous": prev, "last_year": last_year}


# --- charts ------------------------------------------------------------------------------------------

def bucket_key(d: date, bucket: str) -> date:
    if bucket == "week":
        return d - timedelta(days=d.weekday())
    if bucket == "month":
        return d.replace(day=1)
    return d


def timeline(s: Settings, start: date, end: date, bucket: str) -> dict:
    groups: Dict[date, list] = {}
    for d in data(s).between(start, end):
        groups.setdefault(bucket_key(d["d"], bucket), []).append(d)
    out = {"labels": [], "rain": [], "rain_days": [], "wet_hours": [], "cumulative": []}
    running = 0.0
    for key in sorted(groups):
        rain = [d for d in groups[key] if d["rain"] is not None]
        total = sum(d["rain"] for d in rain)
        running += total
        out["labels"].append(key.isoformat())
        out["rain"].append(r1(total) if rain else None)
        out["rain_days"].append(sum(1 for d in rain if d["rain"] >= s.rain_day_mm))
        out["wet_hours"].append(sum(d["wet_hours"] for d in rain))
        out["cumulative"].append(r1(running))
    return out


def day_of_year(d: date) -> int:
    """0-364; 29 February shares a slot with 28 February, so every year has 365."""
    n = (d - date(d.year, 1, 1)).days
    leap = d.year % 4 == 0 and (d.year % 100 != 0 or d.year % 400 == 0)
    return n - 1 if leap and (d.month > 2 or d.day == 29) else n


def year_curve(d: Data, year: int) -> List[Optional[float]]:
    """Rain so far this year, day by day; None before the sensor's first day and after today."""
    curve: List[Optional[float]] = [None] * 365
    running, seen = 0.0, False
    for x in d.between(date(year, 1, 1), date(year, 12, 31)):
        if x["rain"] is not None:
            running += x["rain"]
            seen = True
        if seen:
            curve[day_of_year(x["d"])] = round(running, 1)
    return curve


def complete_years(d: Data) -> List[int]:
    """Years measured from 1 January to 31 December, with no more than a week missing."""
    out = []
    for year in sorted({x["d"].year for x in d.days}):
        days = d.between(date(year, 1, 1), date(year, 12, 31))
        if days and days[0]["d"] == date(year, 1, 1) and days[-1]["d"] == date(year, 12, 31) \
                and sum(1 for x in days if x["rain"] is not None) >= len(days) - 7:
            out.append(year)
    return out


def normal_curve(d: Data) -> Optional[List[float]]:
    years = complete_years(d)
    if not years:
        return None
    curves = [year_curve(d, y) for y in years]
    return [round(sum(c[i] or 0 for c in curves) / len(curves), 1) for i in range(365)]


def cumulative(s: Settings) -> dict:
    """The rain so far each year, so years can be laid on top of each other, with your own average year."""
    d = data(s)
    years = sorted({x["d"].year for x in d.days})[-6:]
    labels = [(date(2001, 1, 1) + timedelta(days=i)).strftime("%m-%d") for i in range(365)]
    return {"labels": labels, "years": [{"year": y, "values": year_curve(d, y)} for y in years],
            "normal": normal_curve(d), "normal_years": len(complete_years(d))}


def normal_to_date(s: Settings, today: date) -> Optional[float]:
    curve = normal_curve(data(s))
    return curve[day_of_year(today)] if curve else None


def in_range(hour: int, start: date, end: date) -> bool:
    return start <= local_dt(hour).date() <= end


def hours(s: Settings, start: date, end: date) -> dict:
    """When the rain falls: share of the rain per hour of the day, and how often each hour is wet."""
    d = data(s)
    rain, wet, seen = [0.0] * 24, [0] * 24, [0] * 24
    for hour, mm in d.hours:
        if in_range(hour, start, end):
            h = local_dt(hour).hour
            rain[h] += mm
            seen[h] += 1
            wet[h] += mm >= WET_MM
    total = sum(rain)
    return {
        "rain_share": [round(100 * v / total, 1) if total else 0 for v in rain],
        "rain": [r1(v) for v in rain],
        "wet_share": [round(100 * w / n, 1) if n else 0 for w, n in zip(wet, seen)],
    }


def calendar(s: Settings, year: int) -> dict:
    d = data(s)
    days = d.between(date(year, 1, 1), date(year, 12, 31))
    years = sorted({x["d"].year for x in d.days}, reverse=True)
    return {"year": year, "years": years, "rain_day_mm": s.rain_day_mm,
            "days": [[x["date"], r1(x["rain"])] for x in days]}


def showers(s: Settings, start: date, end: date) -> dict:
    shs = data(s).showers_between(start, end)
    return {"count": len(shs),
            "biggest": [shower_json(sh) for sh in sorted(shs, key=lambda sh: -sh["mm"])[:10]],
            "latest": [shower_json(sh) for sh in reversed(shs[-10:])]}


# --- records & streaks -------------------------------------------------------------------------------

def streak(days: List[dict], pred: Callable[[dict], Optional[bool]]) -> dict:
    """The longest run of days where pred is true, and the run going on at the end. Unknown days break it."""
    best = {"length": 0, "start": None, "end": None}
    run_start, length = None, 0
    for d in days:
        if pred(d):
            run_start = d["date"] if length == 0 else run_start
            length += 1
            if length > best["length"]:
                best = {"length": length, "start": run_start, "end": d["date"]}
        else:
            length = 0
    return {**best, "current": length}


def wettest_window(days: List[dict], length: int) -> Optional[dict]:
    if len(days) < length:
        return None
    vals = [x["rain"] or 0 for x in days]
    total = sum(vals[:length])
    best = (total, 0)
    for i in range(length, len(vals)):
        total += vals[i] - vals[i - length]
        if total > best[0]:
            best = (total, i - length + 1)
    if best[0] <= 0:
        return None
    return {"mm": r1(best[0]), "start": days[best[1]]["date"], "end": days[best[1] + length - 1]["date"]}


def records(s: Settings, start: date, end: date) -> list:
    d = data(s)
    days = d.between(start, end)
    known = [x for x in days if x["rain"] is not None]
    shs = d.showers_between(start, end)
    out = []

    def add(key, label, value, unit, day=None, until=None, at=None):
        if value is not None:
            out.append({"key": key, "label": label, "value": value, "unit": unit, "date": day, "until": until,
                        "at": at})

    if not known:
        return out
    wet = max(known, key=lambda x: x["rain"])
    if wet["rain"] > 0:
        add("wet", "Vådeste dag", r1(wet["rain"]), "mm", wet["date"])
    peak = max((x for x in known if x["peak"]), key=lambda x: x["peak"], default=None)
    if peak:
        add("hour", "Mest regn på én time", r1(peak["peak"]), "mm", peak["date"],
            at=f"{peak['date']}T{peak['peak_hour']:02d}:00")
    if shs:
        big = max(shs, key=lambda sh: sh["mm"])
        j = shower_json(big)
        add("shower", "Største byge", j["mm"], "mm", j["date"], at=j["start"])
        long_ = max(shs, key=lambda sh: sh["last"] - sh["start"])
        j = shower_json(long_)
        if j["hours"] > 1:
            add("long_shower", "Længste byge", j["hours"], "timer", j["date"], at=j["start"])
    week = wettest_window(days, 7)
    if week and len(days) >= 14:
        add("week", "Vådeste 7 dage", week["mm"], "mm", week["start"], week["end"])
    months_ = {}
    for x in known:
        months_[(x["d"].year, x["d"].month)] = months_.get((x["d"].year, x["d"].month), 0) + x["rain"]
    if len(months_) > 1:
        (y, m), mm = max(months_.items(), key=lambda kv: kv[1])
        add("month", "Vådeste måned", r1(mm), "mm", date(y, m, 1).isoformat(), at=f"{MONTHS[m - 1]} {y}")
    dry = streak(days, lambda x: x["rain"] is not None and x["rain"] < s.rain_day_mm)
    if dry["length"]:
        add("dry", "Længste tørre periode", dry["length"], "dage", dry["start"], dry["end"])
    bone = streak(days, lambda x: x["rain"] is not None and x["rain"] < WET_MM)
    if bone["length"] > 1:
        add("bone_dry", "Flest dage helt uden regn", bone["length"], "dage", bone["start"], bone["end"])
    wet_run = streak(days, lambda x: x["rain"] is not None and x["rain"] >= s.rain_day_mm)
    if wet_run["length"] > 1:
        add("wet_run", "Flest regnvejrsdage i træk", wet_run["length"], "dage", wet_run["start"], wet_run["end"])
    return out


# --- insights ----------------------------------------------------------------------------------------

def fmt_num(v: float, decimals: int = 1) -> str:
    return f"{v:.{decimals}f}".replace(".", ",")


def fmt_date(iso: str) -> str:
    d = date.fromisoformat(iso[:10])
    return f"{d.day}. {MONTHS[d.month - 1]}" + ("" if d.year == date.today().year else f" {d.year}")


def insights(s: Settings, start: date, end: date) -> list:
    d = data(s)
    out = []
    cur = summary(s, start, end)
    ly = cur["last_year"]
    today = date.today()

    if cur["rain"] is not None and ly["rain"] is not None and ly["known_days"] >= 0.7 * cur["days"]:
        diff = cur["rain"] - ly["rain"]
        if abs(diff) >= 1:
            pct = f" ({fmt_num(abs(diff) / ly['rain'] * 100, 0)} %)" if ly["rain"] >= 5 else ""
            out.append({"icon": "rain", "text": f"{fmt_num(abs(diff), 0)} mm {'mere' if diff > 0 else 'mindre'}{pct} "
                                                f"regn end samme periode sidste år ({fmt_num(ly['rain'], 0)} mm)."})

    year_days = [x for x in d.between(date(today.year, 1, 1), today) if x["rain"] is not None]
    normal = normal_to_date(s, today)
    if year_days and year_days[0]["d"] == date(today.year, 1, 1) and normal:
        so_far = sum(x["rain"] for x in year_days)
        pct = (so_far - normal) / normal * 100
        if abs(pct) < 5:
            text = f"{fmt_num(so_far, 0)} mm i år: lige omkring dit gennemsnit til dato ({fmt_num(normal, 0)} mm)."
        else:
            text = (f"{fmt_num(so_far, 0)} mm i år: {fmt_num(abs(pct), 0)} % {'over' if pct > 0 else 'under'} "
                    f"dit gennemsnit til dato ({fmt_num(normal, 0)} mm).")
        out.append({"icon": "chart", "text": text})

    known = [x for x in d.days if x["rain"] is not None]
    if known:
        dry = streak(known, lambda x: x["rain"] < s.rain_day_mm)["current"]
        last_wet = next((x for x in reversed(known) if x["rain"] >= s.rain_day_mm), None)
        if dry >= 3:
            since = f" Sidst var {fmt_date(last_wet['date'])}." if last_wet else ""
            out.append({"icon": "sun", "text": f"Det har ikke regnet mindst {fmt_num(s.rain_day_mm)} mm "
                                               f"på en dag i {dry} dage.{since}"})
        wet = streak(known, lambda x: x["rain"] >= s.rain_day_mm)["current"]
        if wet >= 3:
            out.append({"icon": "rain", "text": f"{wet} regnvejrsdage i træk."})

    out.extend(month_rank(s, today))

    big = cur["biggest_shower"]
    if big and big["mm"] >= 2:
        out.append({"icon": "storm", "text": f"Periodens største byge: {fmt_num(big['mm'])} mm på {big['hours']} "
                                             f"time{'r' if big['hours'] != 1 else ''} den {fmt_date(big['date'])} "
                                             f"(op til {fmt_num(big['peak'])} mm på en time)."})
    heavy = next(c for c in cur["classes"] if c["key"] == "kraftig")
    violent = next(c for c in cur["classes"] if c["key"] == "voldsom")
    share = heavy["share"] + violent["share"]
    if share >= 10:
        out.append({"icon": "storm", "text": f"{fmt_num(share, 0)} % af regnen faldt som kraftig regn "
                                             f"(mindst {fmt_num(HEAVY_MM, 0)} mm på en time)."})

    h = hours(s, start, end)
    if sum(h["rain"]) >= 20:
        third = max(range(8), key=lambda i: sum(h["rain_share"][i * 3:i * 3 + 3]))
        pct = sum(h["rain_share"][third * 3:third * 3 + 3])
        if pct >= 1.5 * 100 / 8:
            out.append({"icon": "clock", "text": f"Regnen falder oftest mellem kl. {third * 3:02d} og "
                                                 f"{(third * 3 + 3) % 24:02d} ({fmt_num(pct, 0)} % af nedbøren)."})
    if cur["per_rain_day"] is not None and cur["rain_days"] >= 5:
        out.append({"icon": "drop", "text": f"En regnvejrsdag giver i snit {fmt_num(cur['per_rain_day'])} mm."})
    return out


def month_rank(s: Settings, today: date) -> list:
    """How the month so far ranks against the same days of the month in other years."""
    d = data(s)
    rows = []
    for year in sorted({x["d"].year for x in d.days}):
        start = date(year, today.month, 1)
        end = start.replace(day=min(today.day, 28 if today.month == 2 else today.day))
        days = [x for x in d.between(start, end) if x["rain"] is not None]
        if len(days) >= 0.8 * ((end - start).days + 1):
            rows.append((year, sum(x["rain"] for x in days)))
    if len(rows) < 2 or rows[-1][0] != today.year or today.day < 5:
        return []
    mine = rows[-1][1]
    rank = 1 + sum(1 for _, v in rows if v > mine)
    month = MONTHS[today.month - 1]
    if rank == 1:
        text = f"Den vådeste {month} i målingerne indtil videre ({len(rows)} år)."
    elif rank == len(rows):
        text = f"Den tørreste {month} i målingerne indtil videre ({len(rows)} år)."
    else:
        text = f"Nummer {rank} af {len(rows)} på listen over vådeste {month} indtil videre."
    return [{"icon": "calendar", "text": text}]


# --- months, seasons & years -----------------------------------------------------------------------

def months(s: Settings) -> list:
    d = data(s)
    groups: Dict[tuple, list] = {}
    for x in d.days:
        groups.setdefault((x["d"].year, x["d"].month), []).append(x)
    out = []
    for (year, month), ds in sorted(groups.items(), reverse=True):
        p = period(ds, d.showers_between(ds[0]["d"], ds[-1]["d"]), s)
        out.append({"year": year, "month": month, "name": MONTHS[month - 1], **p})
    return out


def month_normals(d: Data) -> List[Optional[float]]:
    """The average of each calendar month over the complete months measured."""
    sums: List[list] = [[] for _ in range(12)]
    this_month = date.today().replace(day=1)
    for year in sorted({x["d"].year for x in d.days}):
        for m in range(12):
            start = date(year, m + 1, 1)
            if start >= this_month:
                break
            end = (start + timedelta(days=32)).replace(day=1) - timedelta(days=1)
            ds = d.between(start, end)
            known = [x["rain"] for x in ds if x["rain"] is not None]
            if ds and ds[0]["d"] == start and ds[-1]["d"] == end and len(known) >= len(ds) - 3:
                sums[m].append(sum(known) * len(ds) / len(known))
    return [r1(avg(v)) for v in sums]


def seasons(s: Settings) -> dict:
    d = data(s)
    keys = sorted({season_of(x["d"]) for x in d.days}, reverse=True)
    rows, by_index = [], [[] for _ in range(4)]
    for year, idx in keys:
        start, end = season_bounds(year, idx)
        days = d.between(start, end)
        p = period(days, d.showers_between(start, end), s)
        complete = bool(days) and days[0]["d"] == start and end < date.today() and p["known_days"] >= len(days) - 5
        if complete:
            by_index[idx].append(p["rain"])
        rows.append({"year": year, "index": idx, "season": SEASONS[idx], "name": season_name(year, idx),
                     "start": start.isoformat(), "end": end.isoformat(), "complete": complete, **p})
    normal = [r1(avg(v)) for v in by_index]
    for r in rows:
        n = normal[r["index"]]
        r["normal"] = n if len(by_index[r["index"]]) > (1 if r["complete"] else 0) else None
    return {"seasons": rows, "names": SEASONS, "normal": normal}


def years(s: Settings) -> dict:
    d = data(s)
    by_year: Dict[int, list] = {}
    for x in d.days:
        by_year.setdefault(x["d"].year, []).append(x)
    out = []
    for year in sorted(by_year):
        rain, rdays = [None] * 12, [None] * 12
        for m in range(12):
            ds = [x for x in by_year[year] if x["d"].month == m + 1 and x["rain"] is not None]
            rain[m] = r1(sum(x["rain"] for x in ds)) if ds else None
            rdays[m] = sum(1 for x in ds if x["rain"] >= s.rain_day_mm) if ds else None
        ds = by_year[year]
        p = period(ds, d.showers_between(ds[0]["d"], ds[-1]["d"]), s)
        out.append({**p, "year": year, "month_rain": rain, "month_rain_days": rdays,
                    "complete": year in complete_years(d)})
    normal = month_normals(d)
    full = complete_years(d)
    return {
        "years": out,
        "months": MONTHS,
        # the average of the complete months measured, so a year can be compared with "normal" for this place
        "normal": {"rain": normal, "year": r1(sum(normal)) if all(v is not None for v in normal) else None,
                   "years": len(full)},
    }


# --- one day -----------------------------------------------------------------------------------------

def sample_increments(entity: str, start: float, end: float) -> list:
    """(ts, mm) from the raw readings between start and end, with the reading before start as baseline."""
    before = db.query("SELECT ts, value FROM samples WHERE entity=? AND ts<? ORDER BY ts DESC LIMIT 1", (entity, start))
    rows = db.query("SELECT ts, value FROM samples WHERE entity=? AND ts>=? AND ts<? ORDER BY ts", (entity, start, end))
    if not rows:
        return []
    incs = rain_increments([(r["ts"], r["value"]) for r in before + rows])
    return incs[1:] if before else incs


def day(s: Settings, when: date) -> Optional[dict]:
    d = data(s)
    i = d.index.get(when)
    if i is None:
        return None
    x = d.days[i]
    hourly = x["hourly"] or [0.0] * 24
    running, cum = 0.0, []
    for v in hourly:
        running += v
        cum.append(r1(running))
    start = datetime.combine(when, datetime.min.time()).timestamp()
    fine = [0.0] * 144  # 10-minute steps from the raw readings, when there are any
    incs = sample_increments(s.rain_entity, start, start + 86400) if s.rain_entity else []
    for ts, mm in incs:
        dt = local_dt(ts)
        if dt.date() == when:
            fine[dt.hour * 6 + dt.minute // 10] += mm
    shs = [shower_json(sh) for sh in d.showers
           if sh["start"] < start + 86400 and sh["last"] + 3600 > start and sh["mm"] >= MIN_SHOWER_MM]
    return {
        "date": x["date"],
        "summary": {"rain": r1(x["rain"]), "wet_hours": x["wet_hours"], "peak": r1(x["peak"]),
                    "peak_at": f"{x['date']}T{x['peak_hour']:02d}:00" if x["peak_hour"] is not None else None},
        "prev": d.days[i - 1]["date"] if i > 0 else None,
        "next": d.days[i + 1]["date"] if i + 1 < len(d.days) else None,
        "rain": [r1(v) for v in hourly],
        "cumulative": cum,
        "fine": [round(v, 2) for v in fine] if len(incs) >= 6 and sum(fine) > 0 else None,
        "showers": shs,
        "same_day": same_day(s, when),
    }


def same_day(s: Settings, when: date) -> list:
    """The same date in earlier years."""
    out = []
    d = data(s)
    for years_back in range(1, 30):
        other = shift_year(when, -years_back)
        if d.first is None or other < d.first:
            break
        i = d.index.get(other)
        if i is not None and d.days[i]["rain"] is not None:
            x = d.days[i]
            month = d.between(other.replace(day=1), other)
            out.append({"date": x["date"], "rain": r1(x["rain"]), "wet_hours": x["wet_hours"], "peak": r1(x["peak"]),
                        "month_to_date": r1(sum(m["rain"] or 0 for m in month))})
    return out


# --- now ----------------------------------------------------------------------------------------------

def latest_value(entity: str) -> Optional[dict]:
    rows = db.query("SELECT ts, value FROM samples WHERE entity=? ORDER BY ts DESC LIMIT 1", (entity,))
    return rows[0] if rows else None


def last_rain_ts(s: Settings, now_ts: float) -> Optional[float]:
    """When it last rained: the newest raw reading that rose, else the end of the newest wet hour."""
    if s.rain_entity:
        for ts, mm in reversed(sample_increments(s.rain_entity, now_ts - 2 * 86400, now_ts + 60)):
            if mm >= 0.05:
                return ts
    wet = next((h for h, mm in reversed(data(s).hours) if mm >= WET_MM), None)
    return None if wet is None else min(now_ts, wet + 3600)


def rain_since(s: Settings, since: float, now_ts: float) -> float:
    """Rain from `since` until now: whole hours from the hourly rows, the current hour from the raw readings."""
    d = data(s)
    hour_now = int(now_ts // 3600 * 3600)
    total = sum(mm for h, mm in d.hours if since <= h < hour_now)
    if s.rain_entity:
        total += sum(mm for _, mm in sample_increments(s.rain_entity, max(since, hour_now), now_ts + 60))
    return total


def now(s: Settings, current: Dict[str, dict], now_ts: float) -> dict:
    cur = dict(current.get(s.rain_entity) or {})
    if cur.get("value") is None and s.rain_entity:  # no live value (yet): fall back to the newest stored reading
        last = latest_value(s.rain_entity)
        if last:
            cur.update(value=last["value"], ts=last["ts"])
    cur.setdefault("unit", db.get_meta(f"unit:{s.rain_entity}", "mm"))
    cur.setdefault("name", db.get_meta(f"name:{s.rain_entity}", s.rain_entity))
    cur["entity"] = s.rain_entity
    if cur.get("value") is not None:
        cur["value"] = r1(cur["value"])
    d = data(s)
    today = date.fromtimestamp(now_ts)
    i = d.index.get(today)
    last = last_rain_ts(s, now_ts)
    gap = s.shower_gap_hours * 3600
    ongoing = d.showers[-1] if d.showers and last and now_ts - last < gap else None
    month = d.between(today.replace(day=1), today)
    year = d.between(date(today.year, 1, 1), today)
    return {
        "sensor": cur,
        "today": r1(d.days[i]["rain"]) if i is not None else None,
        "last_hour": r1(rain_since(s, now_ts - 3600, now_ts)),
        "last_24h": r1(rain_since(s, now_ts - 86400, now_ts)),
        "raining": bool(last and now_ts - last < 3600),
        "last_rain": last,
        "shower": shower_json(ongoing) if ongoing else None,
        "month": r1(sum(x["rain"] or 0 for x in month)) if month else None,
        "year": r1(sum(x["rain"] or 0 for x in year)) if year else None,
    }


# --- export -------------------------------------------------------------------------------------------

def export_csv(s: Settings, start: date, end: date) -> str:
    """Semicolons and decimal commas, with a BOM, so it opens straight in Danish Excel."""
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow(["dato", "nedbør mm", "timer med regn", "mest på en time mm"])
    num = lambda v: "" if v is None else fmt_num(v)  # noqa: E731
    for x in data(s).between(start, end):
        w.writerow([x["date"], num(x["rain"]), "" if x["wet_hours"] is None else x["wet_hours"], num(x["peak"])])
    return "﻿" + buf.getvalue()
