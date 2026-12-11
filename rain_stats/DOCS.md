# Rain Stats

Add-on'et laver regnstatistik ud fra din egen regnmåler i Home Assistant: hvor meget det regner, hvornår, hvor kraftigt og i hvor lange byger, sammenlignet med tidligere år og dit eget gennemsnit.

## Opsætning

1. Vælg din regnsensor under add-on'ets **Konfiguration** (standard er `sensor.regn`).
2. Start add-on'et.
3. Åbn **Regnstatistik** i sidemenuen.

Add-on'et taler direkte med Home Assistant, så der skal ikke oprettes nogen adgangsnøgle.

Regnsensoren skal vise nedbør i mm. Både en "regn i dag"-sensor, der nulstilles ved midnat, og en tæller, der bare vokser, virker: add-on'et tæller, hvor meget sensoren stiger, og et fald betyder, at den er nulstillet.

Prikken ved titlen viser forbindelsen: grøn betyder forbundet, rød betyder fejl (hold musen over den for at se detaljer), og grå betyder, at der ikke er nogen forbindelse sat op.

## Historik fra før add-on'et

Første gang add-on'et starter, henter det det, Home Assistant allerede har gemt:

- **Langtidsstatistik:** Sensorens værdi time for time, så langt tilbage som Home Assistant har registreret den. Det kræver, at sensoren har en `state_class` (fx `total_increasing`). Ellers skriver loggen en advarsel.
- **Rå historik:** De enkelte målinger fra recorderen, normalt de seneste 10 dage. De giver dagssiderne nedbør pr. 10 minutter.

Derefter følger add-on'et sensoren live og henter ny langtidsstatistik én gang i timen.

## Siderne

- **Oversigt:** nedbør nu, i dag, denne måned og i år; nøgletal for perioden sammenlignet med sidste år; nedbør pr. dag, uge eller måned; årets regn lagt oven på tidligere år og dit gennemsnit; rekorder; hvornår på døgnet det regner; hvor kraftigt det regner; de største og seneste byger og en kalender.
- **År og sæsoner:** nedbør pr. måned og sæson for hvert år sammenlignet med dit gennemsnit, og tabeller over år, sæsoner og måneder.
- **Årets regn:** en årsoversigt med årets "personlighed", en stribe med hver dags regn, vådeste dag, kraftigste time, største byge, vådeste og tørreste måned, sæsonerne og året i tal.
- **Dagssider:** klik på en dag i en graf, kalenderen eller en tabel for at se døgnet time for time (eller pr. 10 minutter), dagens byger og samme dato tidligere år.

Sæsonerne er de meteorologiske: forår er marts–maj, sommer juni–august, efterår september–november og vinter december–februar. En vinter hører til det år, den begynder i.

Regnens styrke deles i fire klasser efter nedbøren på en time: let (under 2,5 mm), moderat (2,5–10 mm), kraftig (10–50 mm) og voldsom (over 50 mm).

## Indstillinger

| Indstilling | Betydning |
|---|---|
| `rain_entity` | Sensoren med nedbør i mm. |
| `rain_day_mm` | Hvor meget regn der skal falde på en dag, før den tæller som regnvejrsdag. DMI bruger 1 mm. |
| `shower_gap_hours` | Så mange tørre timer i træk afslutter en byge. Standard er 3. |
| `publish_sensors` | Opretter `sensor.rain_stats_*` i Home Assistant. Se [Sensorer i Home Assistant](#sensorer-i-home-assistant). |
| `fire_events` | Sender hændelsen `rain_stats_record` ved rekorder. Se [Hændelser ved rekorder](#hændelser-ved-rekorder). |

## Sensorer i Home Assistant

Med `publish_sensors` opretter add-on'et disse sensorer, som du kan bruge på dashboards og i automationer:

| Sensor | Indhold |
|---|---|
| `binary_sensor.rain_stats_raining` | Tændt, når det har regnet inden for den seneste time |
| `sensor.rain_stats_rain_last_hour` | Nedbør den seneste time |
| `sensor.rain_stats_rain_24h` | Nedbør de seneste 24 timer |
| `sensor.rain_stats_rain_today` | Nedbør i dag |
| `sensor.rain_stats_rain_7d` | Nedbør de seneste 7 dage |
| `sensor.rain_stats_rain_30d` | Nedbør de seneste 30 dage |
| `sensor.rain_stats_rain_month` | Nedbør denne måned (attributter: samme periode sidste år, normalt for hele måneden) |
| `sensor.rain_stats_rain_season` | Nedbør denne sæson (attributter: sæsonen, normalt for hele sæsonen og de seneste hele sæsoner: `last_forår`, `last_sommer`, ...) |
| `sensor.rain_stats_rain_year` | Nedbør i år (attributter: hver måned i år, samme periode sidste år, normalt til dato) |
| `sensor.rain_stats_rain_year_deviation` | Årets nedbør indtil nu i procent over eller under dit gennemsnit til samme dato |
| `sensor.rain_stats_days_since_rain` | Dage siden sidste regnvejrsdag |
| `sensor.rain_stats_hours_since_rain` | Timer siden det sidst regnede |
| `sensor.rain_stats_last_shower` | Den seneste byge i mm (attributter: start, slut, varighed, mest på en time, og om den stadig er i gang) |

Sensorerne opdateres hvert 5. minut. Home Assistant glemmer dem, når den genstarter, men de kommer igen inden for få minutter. De har ikke noget unikt id, så de kan ikke omdøbes i brugerfladen.

Månedernes og sæsonernes totaler regnes ud fra historikken, så der skal ikke bruges `input_number`-hjælpere eller automationer ved midnat for at gemme dem.

Eksempel: Vand ikke haven, hvis det har regnet mindst 5 mm det seneste døgn:

```yaml
condition:
  - condition: numeric_state
    entity_id: sensor.rain_stats_rain_24h
    below: 5
```

## Hændelser ved rekorder

Med `fire_events` sender add-on'et hændelsen `rain_stats_record`, når:

| `kind` | Hvornår |
|---|---|
| `year_wettest_day` / `alltime_wettest_day` | Årets eller målingernes vådeste dag (mindst 5 mm) |
| `year_wettest_hour` / `alltime_wettest_hour` | Årets eller målingernes kraftigste regn på en time (mindst 3 mm) |
| `alltime_biggest_shower` | Målingernes største byge (mindst 10 mm) |
| `rain_after_drought` | Den første regnvejrsdag efter mindst 14 tørre dage |

Hver hændelse sendes højst én gang pr. dag og slags. Årsrekorder kræver mindst 30 dages målinger i året, og rekorder for alle målinger kræver et års målinger. Hændelsen har `value`, `unit`, `date`, `previous` (den gamle rekord) og en færdig `text` på dansk.

Eksempel: Send en notifikation:

```yaml
triggers:
  - trigger: event
    event_type: rain_stats_record
actions:
  - action: notify.notify
    data:
      message: "{{ trigger.event.data.text }}"
```

## Databasen

Målingerne gemmes i `rain_stats.db` i add-on'ets konfigurationsmappe (`addon_configs/<slug>`), som du kan nå over Samba. Den kommer med i Home Assistants backup.

## Eksport

Knappen **↓ CSV** henter dagsværdierne i den valgte periode: dato, nedbør, timer med regn og mest på en time. Filen bruger semikolon og decimalkomma, så den åbner direkte i dansk Excel.
