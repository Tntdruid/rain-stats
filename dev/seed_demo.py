"""Fill a database with made-up but plausible Danish rain, for local development and the tests.

    .venv/Scripts/python dev/seed_demo.py

Two and a half years of hourly statistics (as if they came from Home Assistant's recorder) from a
"rain today" sensor that resets at midnight, plus raw readings every ten minutes for the last three days.
Winters bring long spells of light rain, summers fewer but heavier showers.
"""
import math
import os
import random
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("DATA_DIR", str(ROOT / "dev" / "data"))
os.environ.setdefault("DB_DIR", os.environ["DATA_DIR"])
sys.path.insert(0, str(ROOT / "rain_stats" / "app"))

import db  # noqa: E402
from config import DB_DIR, Settings  # noqa: E402

RAIN = Settings.rain_entity


def main() -> None:
    path = DB_DIR / db.DB_NAME
    for suffix in ("", "-wal", "-shm"):
        p = path.with_name(db.DB_NAME + suffix)
        if p.exists():
            p.unlink()
    rnd = random.Random(42)
    now = int(time.time()) // 600 * 600
    start = (now - int(2.5 * 365 * 86400)) // 3600 * 3600
    raw_from = (now - 3 * 86400) // 3600 * 3600
    hourly, samples = [], []
    today_mm, shower_left, rate = 0.0, 0, 0.0
    for t in range(start, now + 1, 600):
        dt = datetime.fromtimestamp(t)
        if dt.hour == 0 and dt.minute == 0:
            today_mm = 0.0
        if dt.minute == 0:
            doy = dt.timetuple().tm_yday
            summer = 0.5 - 0.5 * math.cos(2 * math.pi * (doy - 15) / 365)  # 0 in January, 1 in July
            if shower_left > 0:
                shower_left -= 1
                rate = min(40.0, rate * rnd.uniform(0.4, 1.2)) if rnd.random() < 0.85 else 0.0
            elif rnd.random() < 0.035 - 0.012 * summer + (0.012 if 14 <= dt.hour <= 19 else 0) * summer:
                if rnd.random() < 0.15 + 0.35 * summer:  # a convective shower: short and heavy
                    shower_left, rate = rnd.randint(1, 3), rnd.expovariate(1 / (2 + 4 * summer))
                else:  # a front: long and light
                    shower_left, rate = rnd.randint(3, 14), rnd.expovariate(1 / 0.6)
            else:
                rate = 0.0
        if rate > 0:
            today_mm += round(rate / 6, 2)
        if t < raw_from:
            if dt.minute == 50:  # the recorder's state at the end of the hour
                v = round(today_mm, 1)
                hourly.append((t - 50 * 60, v, v, v))
        else:
            samples.append((t, round(today_mm, 1)))
    db.add_hourly(RAIN, hourly)
    db.add_samples(RAIN, samples)
    db.set_meta(f"unit:{RAIN}", "mm")
    db.set_meta(f"name:{RAIN}", "Regn")
    db.set_meta(f"class:{RAIN}", "precipitation")
    print(f"demo data written to {path}: {len(hourly)} hours, {len(samples)} readings")


if __name__ == "__main__":
    main()
