const PALETTE = ["#0369a1", "#0891b2", "#7c3aed", "#16a34a", "#eab308", "#ec4899", "#14b8a6", "#ef4444", "#64748b"];
const ICONS = { rain: "🌧️", sun: "☀️", storm: "⛈️", clock: "🕒", drop: "💧", chart: "📈", calendar: "📅" };
const CLASS_COLORS = { let: "#7dd3fc", moderat: "#0891b2", kraftig: "#1e40af", voldsom: "#7c3aed" };
const SEASON_ICONS = { vinter: "❄️", "forår": "🌱", sommer: "☀️", "efterår": "🍂" };
const MONTHS_SHORT = ["jan", "feb", "mar", "apr", "maj", "jun", "jul", "aug", "sep", "okt", "nov", "dec"];

const state = { range: "30", bucket: null, meta: null, calYear: null, showerKind: "biggest", showers: null, marker: null, quiet: false };
const charts = {};

const $ = (sel) => document.querySelector(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const fmt = (n, d = 1) => (n == null ? "–" : Number(n).toLocaleString("da-DK", { minimumFractionDigits: d, maximumFractionDigits: d }));
const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const parseIso = (s) => new Date(s.length > 10 ? s : s + "T00:00:00");
const dayLink = (s) => `#/day/${s.slice(0, 10)}`;
const mm = (v, d = 1) => (v == null ? "–" : `${fmt(v, d)} mm`);

function fmtDate(s, withYear = false) {
  const d = parseIso(s);
  const year = withYear || d.getFullYear() !== new Date().getFullYear();
  return d.toLocaleDateString("da-DK", { day: "numeric", month: "short", ...(year ? { year: "numeric" } : {}) });
}
const fmtTime = (s) => parseIso(s).toLocaleTimeString("da-DK", { hour: "2-digit", minute: "2-digit" });
const fmtDateTime = (s, withYear = false) => `${fmtDate(s, withYear)} kl. ${fmtTime(s)}`;

function ago(ts) {
  const s = Date.now() / 1000 - ts;
  if (s < 3600) return `${Math.max(1, Math.round(s / 60))} min. siden`;
  if (s < 48 * 3600) return `${Math.round(s / 3600)} timer siden`;
  return `${Math.round(s / 86400)} dage siden`;
}

function rangeParams() {
  const today = new Date();
  const p = new URLSearchParams({ end: iso(today) });
  if (state.range === "year") p.set("start", `${today.getFullYear()}-01-01`);
  else if (state.range !== "all") {
    const start = new Date(today);
    start.setDate(start.getDate() - Number(state.range) + 1);
    p.set("start", iso(start));
  }
  return p;
}

function autoBucket() {
  if (state.range === "7" || state.range === "30") return "day";
  if (state.range !== "all") return "week";
  const first = state.meta?.first_day;
  return first && Date.now() - parseIso(first) > 400 * 86400e3 ? "month" : "week";
}

async function api(path, extra = {}, withRange = true) {
  const p = withRange ? rangeParams() : new URLSearchParams();
  for (const [k, v] of Object.entries(extra)) p.set(k, v);
  const r = await fetch(`api/${path}?${p}`);
  if (!r.ok) throw new Error(`${path}: ${r.status}`);
  return r.json();
}

function chart(id) {
  const el = document.getElementById(id);
  if (charts[id] && charts[id].getDom() !== el) charts[id].dispose();
  if (!charts[id] || charts[id].isDisposed()) charts[id] = echarts.init(el, null, { renderer: "canvas" });
  return charts[id];
}

function baseOption() {
  const text = css("--muted"), line = css("--line");
  return {
    animation: !state.quiet,
    textStyle: { color: text, fontFamily: "inherit" },
    grid: { left: 54, right: 14, top: 30, bottom: 30 },
    tooltip: { trigger: "axis", backgroundColor: css("--card"), borderColor: line, textStyle: { color: css("--text") } },
    legend: { top: 0, textStyle: { color: text }, type: "scroll", itemWidth: 10, itemHeight: 10 },
    xAxis: { type: "category", axisLine: { lineStyle: { color: line } }, axisTick: { show: false } },
    yAxis: { type: "value", splitLine: { lineStyle: { color: line } } },
  };
}

function fmtLabel(s, bucket) {
  const d = parseIso(s);
  if (bucket === "month") return d.toLocaleDateString("da-DK", { month: "short", year: "2-digit" });
  return d.toLocaleDateString("da-DK", { day: "numeric", month: "short" });
}

// --- now ---------------------------------------------------------------------------------------------

function renderNow(n) {
  const items = [];
  const item = (ico, label, big, sub, cls = "") => `<div class="item ${cls}"><div class="ico">${ico}</div><div>
    <div class="label">${label}</div><div class="big">${big}</div><div class="sub">${sub}</div></div></div>`;
  const sh = n.shower;
  items.push(item(n.raining ? "🌧️" : "🌂", "Nedbør i dag", mm(n.today ?? n.sensor.value),
    n.raining ? `<span class="pill live">regner nu</span> ${mm(n.last_hour)} den seneste time` : `${mm(n.last_24h)} de seneste 24 timer`,
    n.raining ? "raining" : ""));
  if (sh) {
    items.push(item("⛈️", "Bygen lige nu", mm(sh.mm), `siden kl. ${fmtTime(sh.start)} · op til ${mm(sh.peak)} på en time`));
  } else {
    items.push(item("☀️", "Sidste regn", n.last_rain ? ago(n.last_rain) : "–",
      n.last_rain ? new Date(n.last_rain * 1000).toLocaleString("da-DK", { weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" }) : ""));
  }
  items.push(item("📅", "Denne måned", mm(n.month, 0), `${mm(n.year, 0)} i år`));
  if (n.sensor.ts) {
    items.push(item("🕒", "Seneste måling", `<span style="font-size:22px">${new Date(n.sensor.ts * 1000).toLocaleTimeString("da-DK", { hour: "2-digit", minute: "2-digit" })}</span>`,
      `${esc(n.sensor.name || "")}: ${mm(n.sensor.value)}`));
  }
  $("#now").innerHTML = items.join("");
}

// --- dashboard ---------------------------------------------------------------------------------------

function delta(cur, prev, unit, label, decimals = 0) {
  if (cur == null || prev == null) return `<div class="delta">&nbsp;</div>`;
  const d = cur - prev;
  if (Math.abs(d) < 0.05) return `<div class="delta">som ${label}</div>`;
  return `<div class="delta ${d > 0 ? "cold" : "warm"}">${d > 0 ? "▲" : "▼"} ${fmt(Math.abs(d), decimals)}${unit} vs. ${label}</div>`;
}

function renderKpis(s) {
  const ref = s.last_year.known_days >= s.known_days * 0.7 && s.last_year.known_days ? s.last_year : s.previous;
  const label = ref === s.last_year ? "sidste år" : "forrige periode";
  const at = (d, text) => (d ? `<a href="${dayLink(d)}">${text || fmtDate(d)}</a>` : "&nbsp;");
  const items = [
    ["Nedbør", s.rain == null ? "–" : `${fmt(s.rain, 0)} mm`, delta(s.rain, ref.rain, " mm", label)],
    ["Regnvejrsdage", `${s.rain_days}`, `<div class="delta">≥ ${fmt(state.meta.rain_day_mm)} mm · ${s.dry_days} tørre</div>`],
    ["Timer med regn", `${s.wet_hours}`, delta(s.wet_hours, ref.wet_hours, " t", label)],
    ["Byger", `${s.showers}`, `<div class="delta">${s.biggest_shower ? `største ${at(s.biggest_shower.date, mm(s.biggest_shower.mm))}` : "&nbsp;"}</div>`],
    ["Vådeste dag", mm(s.wettest), `<div class="delta">${at(s.wettest_date)}</div>`],
    ["Mest på en time", mm(s.peak), `<div class="delta">${s.peak_at ? at(s.peak_at, fmtDateTime(s.peak_at)) : "&nbsp;"}</div>`],
    ["Pr. regnvejrsdag", mm(s.per_rain_day), delta(s.per_rain_day, ref.per_rain_day, " mm", label, 1)],
    ["Kraftig regn", `${s.heavy_hours} t`, `<div class="delta">timer med ≥ ${fmt(state.meta.heavy_mm, 0)} mm</div>`],
  ];
  $("#kpis").innerHTML = items
    .map(([l, v, d]) => `<div class="kpi"><div class="label">${l}</div><div class="value">${v}</div>${d}</div>`)
    .join("");
}

function renderRain(t, bucket) {
  const opt = baseOption();
  opt.legend.data = ["Nedbør", "Samlet"];
  opt.xAxis.data = t.labels.map((l) => fmtLabel(l, bucket));
  opt.yAxis = [
    { type: "value", axisLabel: { formatter: "{value} mm" }, splitLine: { lineStyle: { color: css("--line") } } },
    { type: "value", axisLabel: { formatter: "{value}" }, splitLine: { show: false } },
  ];
  opt.grid.right = 44;
  opt.tooltip.formatter = (ps) => {
    const i = ps[0].dataIndex;
    return `<b>${ps[0].axisValueLabel}</b><br>${mm(t.rain[i])} · ${t.wet_hours[i]} timer med regn` +
      `${bucket !== "day" ? `<br>${t.rain_days[i]} regnvejrsdage` : ""}<br>I alt i perioden: ${mm(t.cumulative[i], 0)}`;
  };
  opt.series = [
    { name: "Nedbør", type: "bar", data: t.rain, itemStyle: { color: css("--rain"), borderRadius: [3, 3, 0, 0] } },
    { name: "Samlet", type: "line", yAxisIndex: 1, data: t.cumulative, symbol: "none", smooth: 0.2,
      lineStyle: { width: 2, color: css("--accent") }, itemStyle: { color: css("--accent") } },
  ];
  $("#rain-hint").textContent = `${fmt(t.cumulative[t.cumulative.length - 1] || 0, 0)} mm i alt`;
  const c = chart("rain-chart");
  c.setOption(opt, true);
  clickToDay(c, t.labels, bucket);
}

function clickToDay(c, labels, bucket) {
  c.off("click");
  c.getZr().off("click");
  if (bucket !== "day") return;
  c.getZr().on("click", (e) => {
    const [i] = c.convertFromPixel({ seriesIndex: 0 }, [e.offsetX, e.offsetY]) || [];
    if (i != null && labels[Math.round(i)]) location.hash = dayLink(labels[Math.round(i)]);
  });
}

function renderCumulative(cum) {
  const opt = baseOption();
  const n = cum.years.length;
  const thisYear = new Date().getFullYear();
  opt.xAxis.data = cum.labels.map((l) => { const [m, d] = l.split("-"); return `${Number(d)}. ${MONTHS_SHORT[Number(m) - 1]}`; });
  opt.xAxis.axisLabel = { interval: (i) => [0, 59, 120, 181, 243, 304].includes(i) };
  opt.yAxis.axisLabel = { formatter: "{value} mm" };
  opt.tooltip.valueFormatter = (v) => mm(v, 0);
  opt.series = cum.years.map((y, i) => ({
    name: String(y.year), type: "line", data: y.values, symbol: "none", smooth: 0.1,
    lineStyle: { width: y.year === thisYear ? 3 : 1.5 }, itemStyle: { color: PALETTE[(n - 1 - i) % PALETTE.length] },
  }));
  if (cum.normal) {
    opt.series.push({ name: "Gennemsnit", type: "line", data: cum.normal, symbol: "none",
      lineStyle: { type: "dashed", width: 1.5, color: css("--muted") }, itemStyle: { color: css("--muted") } });
  }
  $("#cum-hint").textContent = cum.normal ? `stiplet: gennemsnit af ${cum.normal_years} hele år` : "";
  chart("cum-chart").setOption(opt, true);
}

function renderInsights(list) {
  $("#insights").innerHTML = list.length
    ? list.map((i) => `<li><span class="ico">${ICONS[i.icon] || "•"}</span><span>${esc(i.text)}</span></li>`).join("")
    : `<div class="empty">Der kommer indsigter, når der er lidt mere data</div>`;
}

function renderRecords(list) {
  $("#records").innerHTML = list.length
    ? list.map((r) => {
      const value = r.unit === "mm" ? mm(r.value) : `${r.value} ${r.unit}`;
      let when;
      if (r.until && r.until !== r.date) when = `<a href="${dayLink(r.date)}">${fmtDate(r.date)}</a> – <a href="${dayLink(r.until)}">${fmtDate(r.until)}</a>`;
      else if (r.key === "month") when = esc(r.at);
      else if (r.at) when = `<a href="${dayLink(r.date)}">${fmtDateTime(r.at)}</a>`;
      else when = r.date ? `<a href="${dayLink(r.date)}">${fmtDate(r.date)}</a>` : "";
      return `<li><span class="label">${esc(r.label)}</span><span class="value">${value}</span><span class="when">${when}</span></li>`;
    }).join("")
    : `<div class="empty">Ingen data endnu</div>`;
}

function renderHours(h) {
  const labels = [...Array(24).keys()].map((x) => `${String(x).padStart(2, "0")}`);
  const r = baseOption();
  r.legend.data = ["Andel af nedbøren", "Hvor tit det regner"];
  r.xAxis.data = labels;
  r.yAxis.axisLabel = { formatter: "{value} %" };
  r.tooltip.formatter = (ps) => {
    const i = ps[0].dataIndex;
    return `<b>kl. ${labels[i]}–${labels[(i + 1) % 24]}</b><br>${fmt(h.rain_share[i])} % af nedbøren (${mm(h.rain[i], 0)})<br>Regn i ${fmt(h.wet_share[i])} % af timerne`;
  };
  r.series = [
    { name: "Andel af nedbøren", type: "bar", data: h.rain_share, itemStyle: { color: css("--rain"), borderRadius: [3, 3, 0, 0] } },
    { name: "Hvor tit det regner", type: "line", data: h.wet_share, symbol: "none", smooth: 0.3,
      lineStyle: { width: 2, color: css("--accent") }, itemStyle: { color: css("--accent") } },
  ];
  chart("hours-rain").setOption(r, true);
}

function renderClasses(cls) {
  const maxShare = Math.max(1, ...cls.map((c) => c.share));
  $("#classes").innerHTML = cls.map((c) => `<div class="row">
      <div class="name"><b>${c.label}</b><span>${c.to == null ? `over ${fmt(c.from, 0)}` : `${fmt(c.from, c.from < 1 ? 1 : 0)}–${fmt(c.to, c.to < 10 ? 1 : 0)}`} mm/t</span></div>
      <div class="track"><div class="fill" style="width:${(c.share / maxShare) * 100}%;background:${CLASS_COLORS[c.key]}"></div></div>
      <div class="num">${fmt(c.share, 0)} % · ${c.hours} t</div></div>`).join("");
  const opt = baseOption();
  opt.tooltip = { trigger: "item", backgroundColor: css("--card"), borderColor: css("--line"), textStyle: { color: css("--text") },
    formatter: (p) => `<b>${p.name}</b><br>${p.value} timer · ${mm(cls[p.dataIndex].mm, 0)}` };
  opt.legend = { show: false };
  delete opt.xAxis; delete opt.yAxis; delete opt.grid;
  opt.title = { text: "timer med regn", left: "center", top: "middle", textStyle: { color: css("--muted"), fontSize: 12, fontWeight: 400 } };
  opt.series = [{ type: "pie", radius: ["48%", "75%"], data: cls.map((c) => ({ name: c.label, value: c.hours, itemStyle: { color: CLASS_COLORS[c.key] } })),
    label: { color: css("--muted"), formatter: (p) => (p.value ? `${p.name} ${p.value}` : "") }, itemStyle: { borderColor: css("--card"), borderWidth: 2 } }];
  chart("classes-chart").setOption(opt, true);
}

function renderShowers() {
  const s = state.showers;
  if (!s) return;
  $("#showers-hint").textContent = `${s.count} byger på mindst 0,5 mm · en byge slutter efter ${state.meta.shower_gap_hours} tørre timer`;
  const list = s[state.showerKind];
  const most = Math.max(1, ...list.map((x) => x.mm));
  $("#showers").innerHTML = list.length
    ? `<tr><th>Start</th><th>Varighed</th><th>Nedbør</th><th></th><th>Mest på en time</th></tr>` +
      list.map((x) => `<tr><td><a href="${dayLink(x.date)}">${fmtDateTime(x.start)}</a></td>
        <td>${x.hours} t${x.wet_hours !== x.hours ? ` <span class="hint">(${x.wet_hours} med regn)</span>` : ""}</td>
        <td><b>${mm(x.mm)}</b></td><td class="bar"><div class="meter" style="width:${(x.mm / most) * 100}%"></div></td>
        <td>${mm(x.peak)} <span class="hint">kl. ${fmtTime(x.peak_at)}</span></td></tr>`).join("")
    : `<tr><td class="empty">Ingen byger i perioden</td></tr>`;
}

async function loadCalendar() {
  const cal = await api("calendar", state.calYear ? { year: state.calYear } : {}, false);
  state.calYear = cal.year;
  const sel = $("#cal-year");
  sel.innerHTML = (cal.years.length ? cal.years : [cal.year]).map((y) => `<option ${y === cal.year ? "selected" : ""}>${y}</option>`).join("");
  const values = cal.days.filter((d) => d[1] != null);
  const opt = {
    animation: !state.quiet,
    tooltip: { backgroundColor: css("--card"), borderColor: css("--line"), textStyle: { color: css("--text") },
      formatter: (p) => `<b>${fmtDate(p.value[0], true)}</b><br>${mm(p.value[1])}` },
    visualMap: {
      type: "piecewise", orient: "horizontal", left: "center", bottom: 0, itemWidth: 14, itemHeight: 10,
      textStyle: { color: css("--muted") },
      pieces: [
        { value: 0, label: "0", color: css("--line") },
        { gt: 0, lt: cal.rain_day_mm, label: `under ${fmt(cal.rain_day_mm, 0)}`, color: "#cffafe" },
        { gte: cal.rain_day_mm, lt: 5, label: `${fmt(cal.rain_day_mm, 0)}–5`, color: "#67e8f9" },
        { gte: 5, lt: 10, label: "5–10", color: "#0891b2" },
        { gte: 10, lt: 20, label: "10–20", color: "#1e40af" },
        { gte: 20, label: "over 20 mm", color: "#4c1d95" },
      ],
    },
    calendar: {
      range: String(cal.year), top: 24, left: 36, right: 10, cellSize: ["auto", 16],
      splitLine: { lineStyle: { color: css("--line") } }, itemStyle: { color: css("--card"), borderColor: css("--line") },
      dayLabel: { firstDay: 1, nameMap: ["S", "M", "T", "O", "T", "F", "L"], color: css("--muted") },
      monthLabel: { nameMap: MONTHS_SHORT, color: css("--muted") }, yearLabel: { show: false },
    },
    series: [{ type: "heatmap", coordinateSystem: "calendar", data: values }],
  };
  const c = chart("calendar");
  c.setOption(opt, true);
  c.off("click");
  c.on("click", (p) => { location.hash = dayLink(p.value[0]); });
}

async function loadDashboard() {
  const bucket = state.bucket || autoBucket();
  document.querySelectorAll("#bucket button").forEach((b) => b.classList.toggle("on", b.dataset.bucket === bucket));
  const [s, t, ins, rec, h, sh, cum] = await Promise.all([
    api("summary"), api("timeline", { bucket }), api("insights"), api("records"), api("hours"), api("showers"),
    api("cumulative", {}, false),
  ]);
  renderKpis(s);
  renderRain(t, bucket);
  renderInsights(ins);
  renderRecords(rec);
  renderHours(h);
  renderClasses(s.classes);
  renderCumulative(cum);
  state.showers = sh;
  renderShowers();
  await loadCalendar();
  $("#export").href = `api/export.csv?${rangeParams()}`;
}

// --- the year's rain --------------------------------------------------------------------------------

function stripeColor(v) {
  if (v == null) return "transparent";
  if (v < 0.1) return "rgba(255,255,255,.08)";
  const stops = [[0.1, [207, 250, 254]], [2, [103, 232, 249]], [6, [8, 145, 178]], [15, [30, 64, 175]], [30, [76, 29, 149]]];
  if (v >= stops[stops.length - 1][0]) return `rgb(${stops[stops.length - 1][1]})`;
  for (let i = 1; i < stops.length; i++) {
    const [t1, c1] = stops[i], [t0, c0] = stops[i - 1];
    if (v <= t1) {
      const f = (v - t0) / (t1 - t0);
      return `rgb(${c0.map((c, k) => Math.round(c + (c1[k] - c) * f))})`;
    }
  }
  return "transparent";
}

const signed = (v, unit, d = 0) => (v == null ? "" : `${v > 0 ? "+" : v < 0 ? "−" : "±"}${fmt(Math.abs(v), d)}${unit}`);

async function loadWrapped(year) {
  const w = await api("wrapped", year ? { year } : {}, false);
  const sel = $("#wrapped-year");
  sel.innerHTML = (w.years.length ? w.years : [w.year]).map((y) => `<option ${y === w.year ? "selected" : ""}>${y}</option>`).join("");
  sel.onchange = () => { location.hash = `#/wrapped/${sel.value}`; };
  const el = $("#view-wrapped-body");
  if (!w.known_days) { el.innerHTML = `<div class="empty">Ingen målinger for ${w.year}</div>`; return; }
  const p = w.persona;
  const vs = w.normal.rain != null ? `dit gennemsnit (${w.normal.years} år)` : "året før";
  const day = (d) => (d ? `<a href="${dayLink(d)}">${fmtDate(d, true)}</a>` : "–");
  const card = (eyebrow, headline, text, cls = "") => `<div class="wr-card ${cls}"><div class="eyebrow">${eyebrow}</div><div class="headline">${headline}</div><div class="text">${text}</div></div>`;
  const m = w.months, big = w.biggest_shower, long = w.longest_shower;
  const facts = [["Regnvejrsdage", w.rain_days, w.previous.rain_days], ["Timer med regn", w.wet_hours, w.previous.wet_hours],
    ["Byger", w.showers, w.previous.showers], ["Timer med kraftig regn", w.heavy_hours, w.previous.heavy_hours],
    ["Dage med regn", w.wet_days, null], ["Dage med over 10 mm", w.heavy_days, null],
    ["Tørre dage", w.dry_days, null], ["Pr. regnvejrsdag", w.per_rain_day, null, 1]];
  el.innerHTML = `
    <section class="wr-hero">
      <div class="eyebrow">Årets regn ${w.year}${w.complete ? "" : " · indtil videre"}</div>
      <div class="big">${p.icon} ${esc(p.title)}</div>
      <div class="lead">${fmt(w.rain, 0)} mm regn${w.rain_pct != null ? ` (${signed(w.rain_pct, " %")} mod ${vs})` : ""} · ${w.rain_days} regnvejrsdage${w.normal.rain_days != null ? ` (normalt ${w.normal.rain_days})` : ""}</div>
      <div class="stripes rain">${w.stripes.map(([d, v]) => `<a href="${dayLink(d)}" title="${fmtDate(d, true)}: ${mm(v)}" style="background:${stripeColor(v)}"></a>`).join("")}</div>
    </section>
    <div class="wr-row">
      ${w.wettest ? card("Vådeste dag", mm(w.wettest), day(w.wettest_date), "rain") : ""}
      ${w.peak ? card("Kraftigste regn", `${mm(w.peak)} på en time`, w.peak_at ? `<a href="${dayLink(w.peak_at)}">${fmtDateTime(w.peak_at, true)}</a>` : "", "rain") : ""}
      ${big ? card("Største byge", mm(big.mm), `${big.hours} timer fra <a href="${dayLink(big.date)}">${fmtDateTime(big.start, true)}</a>`, "rain") : ""}
      ${long && long.hours > 1 ? card("Længste byge", `${long.hours} timer`, `${mm(long.mm)} fra <a href="${dayLink(long.date)}">${fmtDateTime(long.start, true)}</a>`) : ""}
    </div>
    <div class="wr-row">
      ${m.wettest ? card("Vådeste måned", m.wettest.name, `${mm(m.wettest.value, 0)} · ${m.wettest.rain_days} regnvejrsdage`) : ""}
      ${m.driest ? card("Tørreste måned", m.driest.name, `${mm(m.driest.value, 0)} · ${m.driest.rain_days} regnvejrsdage`) : ""}
      ${w.wettest_week ? card("Vådeste uge", mm(w.wettest_week.mm, 0), `${day(w.wettest_week.start)} – ${day(w.wettest_week.end)}`) : ""}
    </div>
    <div class="wr-row">
      ${w.dry_spell ? card("Længste tørre periode", `${w.dry_spell.length} dage`, `${day(w.dry_spell.start)} – ${day(w.dry_spell.end)}`, "warm") : ""}
      ${w.wet_spell ? card("Flest regnvejrsdage i træk", `${w.wet_spell.length} dage`, `${day(w.wet_spell.start)} – ${day(w.wet_spell.end)}`, "cold") : ""}
      ${card("Første kraftige regn", w.first_heavy ? fmtDate(w.first_heavy) : "ingen", w.first_heavy ? `første time med mindst ${fmt(state.meta.heavy_mm, 0)} mm` : `ingen time med mindst ${fmt(state.meta.heavy_mm, 0)} mm`)}
    </div>
    <div class="seasons-row">
      ${w.seasons.map((s) => card(`${SEASON_ICONS[s.season]} ${esc(s.name)}`, mm(s.rain, 0),
        `${s.complete ? "" : "ikke hele sæsonen · "}${s.normal != null ? `normalt ${mm(s.normal, 0)}` : "&nbsp;"}`)).join("")}
    </div>
    <section class="card">
      <div class="card-head"><h2>Året i tal</h2><span class="hint">${w.previous.rain != null ? "i parentes: året før" : ""}</span></div>
      <div class="facts">
        ${facts.map(([l, v, pv, d = 0]) => `<div><div class="label">${l}</div><div class="value">${fmt(v, d)}${pv != null ? ` <span class="prev">(${fmt(pv, d)})</span>` : ""}</div></div>`).join("")}
      </div>
    </section>
    <section class="card">
      <div class="card-head"><h2>Måned for måned</h2><span class="hint">mm</span></div>
      <div id="wrapped-months" class="chart small"></div>
    </section>`;
  const opt = baseOption();
  opt.legend.show = false;
  opt.xAxis.data = MONTHS_SHORT;
  opt.tooltip.valueFormatter = (v) => mm(v, 0);
  opt.series = [{ name: String(w.year), type: "bar", data: w.month_rain, itemStyle: { color: css("--rain"), borderRadius: [3, 3, 0, 0] } }];
  chart("wrapped-months").setOption(opt, true);
}

// --- years & seasons ---------------------------------------------------------------------------------

async function loadYears() {
  const [y, months, seasons] = await Promise.all([api("years", {}, false), api("months", {}, false), api("seasons", {}, false)]);
  const recent = y.years.slice(-6);
  const r = baseOption();
  r.xAxis.data = MONTHS_SHORT;
  r.tooltip.valueFormatter = (v) => mm(v, 0);
  r.series = recent.map((yr, i) => ({
    name: String(yr.year), type: "bar", data: yr.month_rain, itemStyle: { color: PALETTE[(recent.length - 1 - i) % PALETTE.length] },
  }));
  const hasNormal = y.normal.rain.some((v) => v != null);
  if (hasNormal) {
    r.series.push({ name: "Gennemsnit", type: "line", data: y.normal.rain, symbol: "none",
      lineStyle: { type: "dashed", width: 1.5, color: css("--muted") }, itemStyle: { color: css("--muted") } });
  }
  $("#normal-hint").textContent = hasNormal ? `stiplet: gennemsnit af dine hele måneder${y.normal.year != null ? ` (${fmt(y.normal.year, 0)} mm om året)` : ""}` : "";
  chart("years-rain").setOption(r, true);

  // seasons: one group per season, one bar per season-year
  const order = [1, 2, 3, 0];
  const byYear = {};
  for (const s of seasons.seasons) (byYear[s.year] ||= {})[s.index] = s;
  const syears = Object.keys(byYear).map(Number).sort().slice(-6);
  const so = baseOption();
  so.xAxis.data = order.map((i) => `${SEASON_ICONS[seasons.names[i]]} ${seasons.names[i]}`);
  so.tooltip.formatter = (ps) => `<b>${ps[0].axisValueLabel}</b><br>` + ps.filter((p) => p.value != null)
    .map((p) => `${p.marker}${esc(p.data?.label || p.seriesName)}: ${mm(p.value, 0)}${p.data?.partial ? " (ikke hele)" : ""}`).join("<br>");
  so.series = syears.map((yr, i) => ({
    name: String(yr), type: "bar", itemStyle: { color: PALETTE[(syears.length - 1 - i) % PALETTE.length] },
    data: order.map((idx) => { const s = byYear[yr][idx]; return s ? { value: s.rain, label: s.name, partial: !s.complete } : null; }),
  }));
  if (seasons.normal.some((v) => v != null)) {
    so.series.push({ name: "Gennemsnit", type: "line", data: order.map((i) => seasons.normal[i]), symbol: "circle", symbolSize: 6,
      lineStyle: { type: "dashed", width: 1.5, color: css("--muted") }, itemStyle: { color: css("--muted") } });
  }
  $("#season-hint").textContent = "vinteren hører til året, den begynder i";
  chart("seasons-chart").setOption(so, true);

  const dayCell = (v, d) => (d ? `<a href="${dayLink(d)}">${mm(v)}</a>` : "–");
  const head = `<tr><th>År</th><th>Nedbør</th><th>Mod normalt</th><th>Regnvejrsdage</th><th>Timer med regn</th><th>Byger</th>
    <th>Vådeste dag</th><th>Mest på en time</th><th>Dage målt</th></tr>`;
  $("#years-table").innerHTML = head + y.years.slice().reverse().map((yr) => {
    const dev = yr.complete && y.normal.year ? (yr.rain - y.normal.year) / y.normal.year * 100 : null;
    return `<tr><td><b>${yr.year}</b>${yr.complete ? "" : ` <span class="hint">delvist</span>`}</td><td>${mm(yr.rain, 0)}</td>
    <td>${dev == null || y.normal.years < 2 ? "–" : `<span class="${dev > 0 ? "cold" : "warm"}">${signed(dev, " %")}</span>`}</td>
    <td>${yr.rain_days}</td><td>${yr.wet_hours}</td><td>${yr.showers}</td>
    <td>${dayCell(yr.wettest, yr.wettest_date)}</td><td>${dayCell(yr.peak, yr.peak_at)}</td><td>${yr.known_days}</td></tr>`;
  }).join("");

  const shead = `<tr><th>Sæson</th><th>Nedbør</th><th>Normalt</th><th>Regnvejrsdage</th><th>Timer med regn</th><th>Byger</th><th>Vådeste dag</th></tr>`;
  $("#seasons-table").innerHTML = shead + seasons.seasons.map((s) => `<tr>
    <td>${SEASON_ICONS[s.season]} ${esc(s.name)}${s.complete ? "" : ` <span class="hint">delvist</span>`}</td><td>${mm(s.rain, 0)}</td>
    <td>${s.normal == null ? "–" : mm(s.normal, 0)}</td><td>${s.rain_days}</td><td>${s.wet_hours}</td><td>${s.showers}</td>
    <td>${dayCell(s.wettest, s.wettest_date)}</td></tr>`).join("");

  const mhead = `<tr><th>Måned</th><th>Nedbør</th><th>Afvigelse</th><th>Regnvejrsdage</th><th>Timer med regn</th><th>Byger</th>
    <th>Vådeste dag</th><th>Mest på en time</th></tr>`;
  $("#months-table").innerHTML = mhead + months.map((m) => {
    const normal = y.normal.rain[m.month - 1];
    const dev = normal && m.rain != null && y.normal.years > 1 ? m.rain - normal : null;
    return `<tr><td>${m.name} ${m.year}</td><td>${mm(m.rain, 0)}</td>
      <td>${dev == null ? "–" : `<span class="${dev > 0 ? "cold" : "warm"}">${signed(dev, " mm")}</span>`}</td>
      <td>${m.rain_days}</td><td>${m.wet_hours}</td><td>${m.showers}</td>
      <td>${dayCell(m.wettest, m.wettest_date)}</td><td>${dayCell(m.peak, m.peak_at)}</td></tr>`;
  }).join("");
}

// --- one day -----------------------------------------------------------------------------------------

async function loadDay(when) {
  let d;
  try {
    d = await api("day", { date: when }, false);
  } catch {
    $("#day-title").textContent = fmtDate(when, true);
    $("#day-kpis").innerHTML = `<div class="empty">Ingen målinger den dag</div>`;
    return;
  }
  $("#day-title").textContent = parseIso(d.date).toLocaleDateString("da-DK", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
  for (const [id, target] of [["#day-prev", d.prev], ["#day-next", d.next]]) {
    $(id).href = target ? dayLink(target) : "#";
    $(id).classList.toggle("off", !target);
  }
  const s = d.summary;
  $("#day-kpis").innerHTML = [
    ["Nedbør", mm(s.rain)], ["Timer med regn", s.wet_hours ?? "–"],
    ["Mest på en time", s.peak ? `${mm(s.peak)}` : "–", s.peak_at ? `kl. ${fmtTime(s.peak_at)}` : ""],
    ["Byger", d.showers.length],
  ].map(([l, v, sub]) => `<div class="kpi"><div class="label">${l}</div><div class="value">${v}</div>${sub ? `<div class="delta">${sub}</div>` : ""}</div>`).join("");

  const start = parseIso(d.date).getTime();
  const fine = d.fine;
  const step = fine ? 600e3 : 3600e3;
  const bars = fine ? fine.map((v, i) => [start + (i + 0.5) * step, v || null]) : d.rain.map((v, h) => [start + (h + 0.5) * step, v || null]);
  $("#day-hint").textContent = fine ? "nedbør pr. 10 minutter og samlet" : "nedbør pr. time og samlet";
  const opt = baseOption();
  opt.xAxis = { type: "time", min: start, max: start + 86400e3, axisLine: { lineStyle: { color: css("--line") } },
    axisLabel: { formatter: "{HH}:{mm}" }, splitLine: { show: false } };
  opt.yAxis = [
    { type: "value", min: 0, max: (v) => Math.max(v.max * 1.4, fine ? 0.5 : 2), axisLabel: { formatter: (v) => `${fmt(v, v < 1 && v > 0 ? 2 : 0)} mm` },
      splitLine: { lineStyle: { color: css("--line") } } },
    { type: "value", min: 0, max: (v) => Math.max(v.max * 1.1, 1), axisLabel: { formatter: (v) => `${fmt(v, 0)} mm` }, splitLine: { show: false } },
  ];
  opt.grid.right = 54;
  opt.tooltip.valueFormatter = (v) => mm(v, fine ? 2 : 1);
  opt.series = [
    { name: fine ? "Pr. 10 min." : "Pr. time", type: "bar", data: bars, barMaxWidth: 18,
      itemStyle: { color: css("--rain"), borderRadius: [3, 3, 0, 0] } },
    { name: "Samlet", type: "line", yAxisIndex: 1, symbol: "none",
      data: [[start, 0], ...d.cumulative.map((v, h) => [start + (h + 1) * 3600e3, v])],
      lineStyle: { width: 2, color: css("--accent") }, itemStyle: { color: css("--accent") } },
  ];
  chart("day-chart").setOption(opt, true);

  $("#day-showers-card").hidden = !d.showers.length;
  $("#day-showers").innerHTML = `<tr><th>Start</th><th>Slut</th><th>Varighed</th><th>Nedbør</th><th>Mest på en time</th></tr>` +
    d.showers.map((x) => `<tr><td>${fmtDateTime(x.start)}</td><td>${fmtDateTime(x.end)}</td><td>${x.hours} t</td>
      <td><b>${mm(x.mm)}</b></td><td>${mm(x.peak)} <span class="hint">kl. ${fmtTime(x.peak_at)}</span></td></tr>`).join("");

  $("#day-same-card").hidden = !d.same_day.length;
  $("#day-same").innerHTML = `<tr><th>Dato</th><th>Nedbør</th><th>Timer med regn</th><th>Mest på en time</th><th>Måneden til dato</th></tr>` +
    d.same_day.map((x) => `<tr><td><a href="${dayLink(x.date)}">${fmtDate(x.date, true)}</a></td><td>${mm(x.rain)}</td>
      <td>${x.wet_hours ?? "–"}</td><td>${mm(x.peak)}</td><td>${mm(x.month_to_date, 0)}</td></tr>`).join("");
}

// --- routing & refresh -------------------------------------------------------------------------------

function route() {
  const hash = location.hash.replace(/^#\/?/, "");
  const [view, arg] = hash.split("/");
  const name = view === "years" ? "years" : view === "wrapped" ? "wrapped" : view === "day" && arg ? "day" : "dashboard";
  document.querySelectorAll(".view").forEach((v) => (v.hidden = v.id !== `view-${name}`));
  document.querySelectorAll("#nav a").forEach((a) => a.classList.toggle("on", a.dataset.view === name));
  $("#range").hidden = name !== "dashboard";
  $("#export").hidden = name !== "dashboard";
  return { name, arg };
}

async function load() {
  const { name, arg } = route();
  try {
    if (name === "years") await loadYears();
    else if (name === "wrapped") await loadWrapped(arg);
    else if (name === "day") await loadDay(arg);
    else await loadDashboard();
  } catch (e) {
    console.error(e);
  }
  Object.values(charts).forEach((c) => !c.isDisposed() && c.resize());
}

async function loadMeta() {
  state.meta = await api("meta", {}, false);
  const c = state.meta.collector;
  const el = $("#status");
  const stale = c.last_update && Date.now() / 1000 - c.last_update > 3 * 3600;
  el.className = `status ${!c.enabled ? "" : c.connected && !stale ? "ok" : "err"}`;
  el.title = !c.enabled ? "Ingen forbindelse til Home Assistant sat op – viser gemte data"
    : c.last_error ? `Fejl: ${c.last_error}`
    : c.syncing ? "Henter historik fra Home Assistant…"
    : c.connected ? `Forbundet til Home Assistant${c.last_update ? ` · seneste ændring ${new Date(c.last_update * 1000).toLocaleTimeString("da-DK")}` : ""}`
    : "Forbinder…";
}

async function refresh() {
  try {
    const [{ marker }, n] = await Promise.all([api("latest", {}, false), api("now", {}, false)]);
    renderNow(n);
    await loadMeta();
    if (state.marker !== null && marker !== state.marker && !location.hash.startsWith("#/day")) {
      state.quiet = true;
      await load();
      state.quiet = false;
    }
    state.marker = marker;
  } catch (e) {
    console.error(e);
  }
}

function init() {
  try { state.range = localStorage.getItem("rain-range") || state.range; } catch {}
  document.querySelectorAll("#range button").forEach((b) => {
    b.classList.toggle("on", b.dataset.range === state.range);
    b.onclick = () => {
      state.range = b.dataset.range;
      state.bucket = null;
      try { localStorage.setItem("rain-range", state.range); } catch {}
      document.querySelectorAll("#range button").forEach((x) => x.classList.toggle("on", x === b));
      load();
    };
  });
  document.querySelectorAll("#bucket button").forEach((b) => (b.onclick = () => { state.bucket = b.dataset.bucket; load(); }));
  document.querySelectorAll("#shower-kind button").forEach((b) => (b.onclick = () => {
    state.showerKind = b.dataset.kind;
    document.querySelectorAll("#shower-kind button").forEach((x) => x.classList.toggle("on", x === b));
    renderShowers();
  }));
  $("#cal-year").onchange = (e) => { state.calYear = Number(e.target.value); loadCalendar(); };
  window.addEventListener("hashchange", () => { load(); window.scrollTo(0, 0); });
  window.addEventListener("resize", () => Object.values(charts).forEach((c) => !c.isDisposed() && c.resize()));
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => load());

  loadMeta().then(() => Promise.all([load(), refresh()]));
  setInterval(refresh, 30000);
}

init();
