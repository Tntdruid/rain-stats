<p align="center"><img src="assets/logo.png" width="160" alt="Rain Stats logo"></p>

<h1 align="center">Rain Stats</h1>

<p align="center"><a href="https://github.com/Tntdruid/rain-stats/actions/workflows/ci.yaml"><img src="https://github.com/Tntdruid/rain-stats/actions/workflows/ci.yaml/badge.svg" alt="CI"></a></p>

🇬🇧 [English](#english) · 🇩🇰 [Dansk](#dansk)

---

## English

A Home Assistant add-on with rain statistics from your own rain gauge. It is the rain sibling of [Weather Stats](https://github.com/Tntdruid/weather-stats). The add-on's own pages are in Danish.

- Rain now, today, this month and this year, and whether it is raining
- Rain, rain days, hours of rain, showers, the wettest day and the heaviest hour, compared with the same period last year
- Rain per day, week or month, and the year so far laid over earlier years and your own average
- Showers: the biggest and latest, with duration and peak intensity
- How hard it rains: hours and rain per intensity class (light, moderate, heavy, violent)
- When it rains: share of the rain per hour of the day
- Records: wettest day, hour, shower, week and month, longest dry spell and most rain days in a row
- Seasons (spring, summer, autumn, winter) and months compared with your own average
- The year's rain: a yearly summary with the year's character and a stripe of every day's rain
- Day pages hour by hour, or every 10 minutes from the raw readings
- Creates `sensor.rain_stats_*` (rain the last hour, 24 hours, this month, season and year, hours since rain, the latest shower, ...) for dashboards and automations, so no `input_number` helpers or midnight automations are needed
- Fires `rain_stats_record` events on new records and on the first rain after a dry spell
- Uses Home Assistant's long-term statistics, so years of history are there from the first start
- CSV export of daily values (opens directly in Danish Excel)

See [rain_stats/DOCS.md](rain_stats/DOCS.md) for details (in Danish).

### Installation in Home Assistant

1. Go to **Settings → Apps → App store → ⋮ → Repositories**.
2. Add `https://github.com/Tntdruid/rain-stats`.
3. Find **Rain Stats** in the store and install it.
4. Under **Configuration**, pick your rain sensor, then start the add-on.
5. Open **Regnstatistik** in the sidebar.

### Local development with demo data

```bash
python -m venv .venv
.venv/Scripts/pip install -r requirements-dev.txt
curl -L -o rain_stats/app/static/echarts.min.js https://cdn.jsdelivr.net/npm/echarts@5.5.1/dist/echarts.min.js
.venv/Scripts/python dev/seed_demo.py
.venv/Scripts/python dev/run_demo.py
```

Then open http://localhost:8098. If you set `HA_URL` (e.g. `http://homeassistant.local:8123`) and `HA_TOKEN` (a long-lived access token) as environment variables, the local copy collects real data too.

Run the tests with `.venv/Scripts/python -m pytest tests`.

---

## Dansk

Home Assistant-add-on med regnstatistik fra din egen regnmåler. Det er regn-søsteren til [Weather Stats](https://github.com/Tntdruid/weather-stats).

- Regn nu, i dag, denne måned og i år, og om det regner lige nu
- Nedbør, regnvejrsdage, timer med regn, byger, vådeste dag og kraftigste time sammenlignet med samme periode sidste år
- Nedbør pr. dag, uge eller måned, og årets regn indtil nu lagt oven på tidligere år og dit eget gennemsnit
- Byger: de største og de seneste med varighed og største intensitet
- Hvor kraftigt det regner: timer og nedbør pr. klasse (let, moderat, kraftig, voldsom)
- Hvornår det regner: andel af nedbøren pr. time på døgnet
- Rekorder: vådeste dag, time, byge, uge og måned, længste tørre periode og flest regnvejrsdage i træk
- Sæsoner (forår, sommer, efterår, vinter) og måneder sammenlignet med dit eget gennemsnit
- Årets regn: en årsoversigt med årets "personlighed" og en stribe med hver dags regn
- Dagssider time for time eller pr. 10 minutter fra de rå målinger
- Opretter `sensor.rain_stats_*` (nedbør seneste time, døgn, denne måned, sæson og år, timer siden regn, seneste byge, ...) til dashboards og automationer, så der ikke skal bruges `input_number`-hjælpere og automationer ved midnat
- Sender hændelsen `rain_stats_record` ved nye rekorder og ved den første regn efter en tørkeperiode
- Bruger Home Assistants langtidsstatistik, så flere års historik er med fra første start
- Eksport af dagsværdier til CSV (åbner direkte i dansk Excel)

Se [rain_stats/DOCS.md](rain_stats/DOCS.md) for detaljer.

### Installation i Home Assistant

1. Gå til **Indstillinger → Apps → Apps butik → ⋮ → Repositories**.
2. Tilføj `https://github.com/Tntdruid/rain-stats`.
3. Find **Rain Stats** i butikken og installér det.
4. Vælg din regnsensor under **Konfiguration**, og start add-on'et.
5. Åbn **Regnstatistik** i sidemenuen.

### Lokal udvikling med demodata

Se kommandoerne under English ovenfor. Sæt `HA_URL` og `HA_TOKEN` (et langtids-adgangstoken), hvis den lokale udgave også skal hente rigtige data.
