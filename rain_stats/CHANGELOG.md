# Changelog

🇬🇧 English first, 🇩🇰 dansk nedenunder i hver version.

## 0.1.0

🇬🇧
- First version: rain statistics from your own rain gauge in Home Assistant, the rain sibling of Weather Stats
- Fetches Home Assistant's long-term statistics and recorder history, so the history from before the add-on is included, and then follows the sensor live
- Overview with rain now, today, this month and this year; key figures compared with last year; rain per day, week or month; the year so far laid over earlier years and your own average; records; when and how hard it rains; the biggest and latest showers; and a calendar
- Years and seasons: rain per month and season for every year compared with your own average
- The year's rain: a yearly summary with the year's character, a stripe of every day's rain, the wettest day, the heaviest hour, the biggest shower and the year in numbers
- Day pages hour by hour (or every 10 minutes from the raw readings), with the day's showers and the same date in earlier years
- `sensor.rain_stats_*` for dashboards and automations, and `rain_stats_record` events on new records and the first rain after a dry spell
- CSV export of daily values (opens directly in Danish Excel)

🇩🇰
- Første version: regnstatistik fra din egen regnmåler i Home Assistant, regn-søsteren til Weather Stats
- Henter Home Assistants langtidsstatistik og recorder-historik, så historikken fra før add-on'et kommer med, og følger derefter sensoren live
- Oversigt med regn nu, i dag, denne måned og i år; nøgletal sammenlignet med sidste år; nedbør pr. dag, uge eller måned; årets regn lagt oven på tidligere år og dit eget gennemsnit; rekorder; hvornår og hvor kraftigt det regner; de største og seneste byger og en kalender
- År og sæsoner: nedbør pr. måned og sæson for hvert år sammenlignet med dit eget gennemsnit
- Årets regn: en årsoversigt med årets "personlighed", en stribe med hver dags regn, vådeste dag, kraftigste time, største byge og året i tal
- Dagssider time for time (eller pr. 10 minutter fra de rå målinger) med dagens byger og samme dato tidligere år
- `sensor.rain_stats_*` til dashboards og automationer og hændelsen `rain_stats_record` ved nye rekorder og den første regn efter en tørkeperiode
- Eksport af dagsværdier til CSV (åbner direkte i dansk Excel)
