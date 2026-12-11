"""The year's rain: a summary of one year, compared with your own average and the year before."""
from datetime import date
from typing import Optional

import stats
from config import Settings


def years_available(s: Settings) -> list:
    counts: dict = {}
    for x in stats.data(s).days:
        if x["rain"] is not None:
            counts[x["d"].year] = counts.get(x["d"].year, 0) + 1
    return sorted((y for y, n in counts.items() if n >= 30), reverse=True)


def persona(rain_pct: Optional[float], heavy_share: float, rain_days_pct: Optional[float]) -> dict:
    if rain_pct is not None and rain_pct >= 15:
        title, icon = ("Et vådt år med skybrud", "⛈️") if heavy_share >= 15 else ("Et vådt år", "☔")
    elif rain_pct is not None and rain_pct <= -15:
        title, icon = ("Et tørt år med få, men kraftige byger", "🌩️") if heavy_share >= 15 else ("Et tørt år", "🌵")
    elif heavy_share >= 20:
        title, icon = ("Et år med voldsomme byger", "⛈️")
    elif rain_days_pct is not None and rain_days_pct >= 15:
        title, icon = ("Et gråt år med mange regnvejrsdage", "🌧️")
    elif rain_pct is None:
        title, icon = ("Årets regn", "🌦️")
    else:
        title, icon = ("Et helt almindeligt regnår", "🌦️")
    return {"title": title, "icon": icon}


def wrapped(s: Settings, year: int) -> dict:
    d = stats.data(s)
    start, end = date(year, 1, 1), min(date(year, 12, 31), date.today())
    days = d.between(start, end)
    shs = d.showers_between(start, end)
    p = stats.period(days, shs, s)
    prev_year_days = d.between(date(year - 1, 1, 1), date(year - 1, 12, 31))
    complete_years = stats.complete_years(d)
    prev = stats.period(prev_year_days, d.showers_between(date(year - 1, 1, 1), date(year - 1, 12, 31)), s) \
        if year - 1 in complete_years else None
    complete = year in complete_years

    # compare with your own average when the year is complete and there are other complete years to average
    others = [y for y in complete_years if y != year]
    ref_rain = ref_days = None
    if complete and others:
        totals = [stats.period_between(s, date(y, 1, 1), date(y, 12, 31)) for y in others]
        ref_rain = round(sum(t["rain"] for t in totals) / len(totals))
        ref_days = round(sum(t["rain_days"] for t in totals) / len(totals))
    rain_pct = round((p["rain"] - ref_rain) / ref_rain * 100) if p["rain"] is not None and ref_rain else None
    if rain_pct is None and complete and prev and prev["rain"]:  # no average yet: the year before will do
        rain_pct = round((p["rain"] - prev["rain"]) / prev["rain"] * 100)
    days_pct = round((p["rain_days"] - ref_days) / ref_days * 100) if ref_days else None
    cls = stats.classes(days)
    heavy_share = sum(c["share"] for c in cls if c["key"] in ("kraftig", "voldsom"))

    months = [m for m in stats.months(s) if m["year"] == year and m["known_days"] >= 25]

    def pick(rows, fn):
        if not rows:
            return None
        m = fn(rows, key=lambda r: r["rain"])
        return {"name": m["name"], "value": m["rain"], "rain_days": m["rain_days"]}

    seasons = [r for r in stats.seasons(s)["seasons"] if r["year"] == year or (r["index"] == 0 and r["year"] == year - 1)]
    seasons.sort(key=lambda r: (r["year"], r["index"]) if r["index"] else (r["year"] + 1, -1))
    dry = stats.streak(days, lambda x: x["rain"] is not None and x["rain"] < s.rain_day_mm)
    wet = stats.streak(days, lambda x: x["rain"] is not None and x["rain"] >= s.rain_day_mm)
    week = stats.wettest_window(days, 7)
    big = max(shs, key=lambda sh: sh["mm"], default=None)
    long_ = max(shs, key=lambda sh: sh["last"] - sh["start"], default=None)
    first_heavy = next((x for x in days if x["peak"] and x["peak"] >= stats.HEAVY_MM), None)

    return {
        "year": year,
        "complete": bool(complete),
        **p,
        "previous": {k: prev[k] if prev else None for k in ("rain", "rain_days", "wet_hours", "showers", "heavy_hours")},
        "normal": {"rain": ref_rain, "rain_days": ref_days, "years": len(others)},
        "rain_pct": rain_pct,
        "persona": persona(rain_pct, heavy_share, days_pct),
        "classes": cls,
        "months": {"wettest": pick(months, max), "driest": pick(months, min)},
        "month_rain": [next((m["rain"] for m in months if m["month"] == i + 1), None) for i in range(12)],
        "seasons": [{"name": r["name"], "season": r["season"], "rain": r["rain"], "normal": r["normal"],
                     "complete": r["complete"]} for r in seasons],
        "dry_spell": dry if dry["length"] else None,
        "wet_spell": wet if wet["length"] > 1 else None,
        "wettest_week": week,
        "biggest_shower": stats.shower_json(big) if big else None,
        "longest_shower": stats.shower_json(long_) if long_ else None,
        "first_heavy": first_heavy["date"] if first_heavy else None,
        "stripes": [[x["date"], stats.r1(x["rain"])] for x in days],
    }
