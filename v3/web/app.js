"use strict";
const $ = (s, r = document) => r.querySelector(s), main = $("#main");
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const get = async p => { const r = await fetch("/api/" + p); if (!r.ok) throw Error((await r.json()).error); return r.json(); };
const post = async (p, d = {}) => { const r = await fetch("/api/" + p, { method: "POST", headers: { "X-Feeder": "1" }, body: JSON.stringify(d) }); const j = await r.json(); if (!r.ok) throw Error(j.error); return j; };
const toast = m => { const t = $("#toast"); t.textContent = m; t.classList.add("on"); clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.remove("on"), 3400); };
const recall = k => { try { return localStorage.getItem(k); } catch { return null; } }, keep = (k, v) => { try { localStorage.setItem(k, v); } catch { } };
const date = t => new Date(t * 1000), time = t => date(t).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
const dayKey = t => date(t).toDateString();
const dayName = t => { const k = dayKey(t), n = new Date(); if (k === n.toDateString()) return "Today"; n.setDate(n.getDate() - 1); if (k === n.toDateString()) return "Yesterday"; return date(t).toLocaleDateString([], { weekday: "long", month: "long", day: "numeric", ...(date(t).getFullYear() !== new Date().getFullYear() && { year: "numeric" }) }); };
const short = t => date(t).toLocaleDateString([], { month: "short", day: "numeric", year: "numeric" });
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
const best = v => v.photos.reduce((a, p) => (p.fav - a.fav || p.score - a.score) > 0 ? p : a, v.photos[0]);
let S = {}, birds = [], shown = [], leave = null, turn = 0;
const names = () => Object.fromEntries(birds.map(b => [b.id, b.name]));

// A visit with several photos shows the best one big and the others underneath, so it's clear there's more to see.
const tile = v => {
  const p = best(v), rest = v.photos.filter(x => x !== p), more = rest.length - 3; if (!p) return "";
  return `<button class="tile" data-visit="${v.id}"><span class="pic"><img loading="lazy" src="/thumb/${esc(p.file)}" alt="">${v.photos.some(p => p.fav) ? '<i class="heart">♥</i>' : ""}${v.kind === "bird" && !v.confirmed ? "<i>New</i>" : ""}</span>
    ${rest.length ? `<span class="more">${rest.slice(0, 3).map((x, k) => `<span><img loading="lazy" src="/thumb/${esc(x.file)}" alt="">${k === 2 && more > 0 ? `<em>+${more}</em>` : ""}</span>`).join("")}</span>` : ""}
    <b>${esc(v.name || (v.kind === "empty" ? "Nobody home" : "Who's this?"))}</b><small>${time(v.started)}${v.photos.length > 1 ? `, ${v.photos.length} photos` : ""}</small></button>`;
};
const byDay = vs => { const g = new Map(); vs.forEach(v => g.set(dayKey(v.started), [...(g.get(dayKey(v.started)) || []), v])); return [...g.values()]; };
const days = vs => byDay(vs).map(d => `<section><h2>${dayName(d[0].started)}</h2><div class="grid">${d.map(tile).join("")}</div></section>`).join("");

/* ---------- pages ---------- */
const pages = {
  async today(rest, q) {
    let on = true; const was = JSON.stringify([S.news, S.waiting]); leave = () => on = false;
    const look = async () => {      // new birds appear by themselves
      if (!on) return;
      if (!document.hidden && !viewer.open && !party.open && !sheet.open) try {
        const n = await get("status"); if (!on) return;
        if (JSON.stringify([n.news, n.waiting]) !== was && !viewer.open) { const y = scrollY; await show(); return scrollTo(0, y); }
      } catch { }
      setTimeout(look, S.waiting ? 3000 : 8000);
    };
    setTimeout(look, 3000);
    const kind = q.get("kind") || "bird", fav = q.get("fav");
    if (kind !== "bird" || fav) return list(kind, fav);
    const [vs, who] = await Promise.all([get("visits?n=80"), get("visits?kind=unknown&n=30")]);
    shown = [...who, ...vs];
    if (!vs.length && !who.length) return `<h1>Waiting for the first visitor</h1><p class="soft" style="margin-top:12px;max-width:46ch">Fill the feeder and keep watch. Birds show up here by themselves, a few seconds after they land.</p>${S.counts.empty ? `<a class="btn" style="margin-top:20px" href="#today?kind=empty">Nobody home (${S.counts.empty})</a>` : ""}`;
    const today = vs.filter(v => dayKey(v.started) === new Date().toDateString()), pool = today.length ? today : byDay(vs)[0] || [];
    const star = [...pool].sort((a, b) => best(b).fav - best(a).fav || b.score - a.score)[0], n = {};
    pool.forEach(v => n[v.name] = (n[v.name] || 0) + 1);
    const busy = S.waiting ? `<p class="sorting">Looking through ${plural(S.waiting, "new photo")}…</p>` : "";
    const head = today.length ? `${plural(today.length, "visit")} today` : S.daylight ? "Quiet so far today" : "The birds are asleep";
    return `<div class="top"><h1>${head}</h1>${batt()}</div>${busy}
      ${star ? `<button class="hero" data-visit="${star.id}" aria-label="Open the best photo"><img src="/view/${esc(best(star).file)}" alt="${esc(star.name)}"></button>` : ""}
      ${pool.length ? `<p class="soft">${today.length ? "So far" : dayName(pool[0].started)}</p><div class="tally" style="margin-top:2px">${Object.entries(n).sort((a, b) => b[1] - a[1]).map(([k, c]) => `<span><b>${c}</b> ${esc(k)}</span>`).join("")}</div>` : ""}
      ${who.length ? `<section class="who"><h2>Who's this?</h2><p>${plural(S.counts.unknown, "visitor")} I couldn't name for sure.</p><div class="strip">${who.map(tile).join("")}</div></section>` : ""}
      <div id="days">${days(vs)}</div>
      <div class="row" style="margin-top:30px">${vs.length === 80 ? '<button id="more">Show earlier days</button>' : ""}<a class="btn" href="#today?fav=1">Favourites</a><a class="btn" href="#today?kind=empty">Nobody home (${S.counts.empty || 0})</a></div>`;
  },
  async book(id) {
    birds = await get("species");
    if (id) return birdPage(decodeURIComponent(id));
    const got = birds.filter(b => b.visits);
    return `<h1>${got.length ? `${plural(got.length, "bird")} collected` : "An empty bird book"}</h1><p class="soft" style="margin-top:10px">${birds.length - got.length} still to find around here.</p>
      <div class="stamps">${birds.map(b => b.visits ? `<button class="stamp" data-go="book/${esc(b.id)}"><img loading="lazy" src="/thumb/${esc(b.photo)}" alt=""><b>${esc(b.name)}</b><small><span>${plural(b.visits, "visit")}</span></small></button>`
      : `<button class="stamp empty" data-go="book/${esc(b.id)}"><span class="blank"><svg><use href="#bird"/></svg></span><b>${esc(b.name)}</b><small>Not seen yet</small></button>`).join("")}</div>`;
  },
  async live() {
    leave = () => { const i = $("#feed"); if (i) i.src = "data:,"; };
    return `<div class="top"><h1>Live</h1>${batt()}</div><div class="stage" id="stage">${idle()}</div>
      <div class="row" style="margin-top:14px"><button class="main grow" id="snap">Take a photo</button><button id="stop" hidden>Stop</button></div>
      <section><h2>Camera</h2><p class="soft">Changes show in the live picture and apply to every bird photo from now on.</p><div id="cam">${camPanel()}</div></section>`;
  },
  async feeder() {
    const e = await get("energy"), b = S.battery;
    return `<h1>Feeder</h1>
      ${b ? `<div class="batt"><div class="cell ${b.percent < 15 ? "low" : ""}"><i style="width:${Math.max(4, b.percent)}%"></i></div><div><strong>${b.percent}%</strong><br><span class="soft">${b.charging ? "Sun on the panels" : "Running on battery"}</span></div></div>${S.resting ? "<p style='margin-top:12px'>The battery is low, so the feeder has paused photos until the sun is back.</p>" : ""}` : `<p style="margin-top:14px">No battery reading right now. Photos still work.</p>`}
      ${e.length > 2 ? `<section><h2>Battery this week</h2>${chart(e)}</section>` : ""}
      <section><h2>Settings</h2>
      <label class="switch"><span><b>Watch for birds</b><br><span class="soft">Takes photos when something lands, during daylight.</span></span><input type="checkbox" data-set="watching" ${S.settings.watching ? "checked" : ""}></label>
      <label class="switch"><span><b>Late-night sleep</b><br><span class="soft">Turns WiFi off from 11 pm until just before sunrise to save battery. The feeder can't be reached during that time.</span></span><input type="checkbox" data-set="night_wifi_off" ${S.settings.night_wifi_off ? "checked" : ""}></label>
      </section>
      ${S.daylight ? "" : `<section><h2>Try the motion sensor</h2><p class="soft" style="margin:8px 0 14px;max-width:52ch">After dark the feeder ignores movement. This makes it watch for 15 minutes anyway. Photos without a bird go to Nobody home, at the bottom of Today.</p><button id="test">Watch for 15 minutes</button></section>`}
      <section><h2>Details</h2><dl><dt>Last visitor</dt><dd>${S.last ? `${dayName(S.last)}, ${time(S.last)}` : "None yet"}</dd><dt>Daylight</dt><dd>${time(S.sunrise)} to ${time(S.sunset)}</dd><dt>Photos</dt><dd>${S.photos.toLocaleString()}</dd><dt>Space left</dt><dd>${S.free_gb} GB</dd></dl></section>`;
  },
  async workshop() {
    let on = true, prev; jr = 0; leave = () => on = false;
    const tick = async () => {
      if (!on) return;
      try {
        const w = await get("workshop"); if (!on || !$("#w")) return;
        const cpu = prev ? Math.max(0, (w.cpu - prev.cpu) / (w.up - prev.up) * 100).toFixed(0) + "%" : "…"; prev = w;
        const rows = [["Movement right now", w.moving ? "Yes" : "No"], ["Movements since start", `${w.moves}${w.last_move ? `, last at ${time(w.last_move)}` : ""}`], ["Will it take photos?", w.blocked ? `No: ${w.blocked}` : "Yes"], ["Camera", w.camera], ["Photos waiting to be sorted", w.waiting], ...(w.test_left ? [["Night test", `${Math.ceil(w.test_left / 60)} min left`]] : []),
          ["This program", `${cpu} of one CPU core, ${w.used_mb} MB`], ["Memory free", `${w.free_mb} MB`], ["Temperature", w.temp ? `${w.temp.toFixed(0)} °C` : "Unknown"], ["WiFi signal", w.wifi_dbm ? `${w.wifi_dbm} dBm` : "Unknown"], ["Low voltage warning", w.power_low_now ? "Yes, right now" : w.power_low_before ? "Yes, since it started" : "None (Pi Zeros may not report this)"], ["Pi has been on for", w.up > 7200 ? `${(w.up / 3600).toFixed(1)} hours` : `${Math.round(w.up / 60)} minutes`]];
        $("#w").innerHTML = rows.map(([a, b]) => `<dt>${a}</dt><dd>${esc(b)}</dd>`).join("");
        $("#cr").innerHTML = w.crashes.length ? `<h2>Sudden stops</h2><ul class="log">${w.crashes.map(c => `<li>${c.t ? short(c.t) + ", " + time(c.t) : ""}: ${c.pi ? "the whole Pi went down" : "the program crashed"} during <b>${esc(c.step)}</b>${c.volts ? `, battery ${c.volts.toFixed(2)} V` : ""}${c.free ? `, ${c.free} MB free` : ""}</li>`).join("")}</ul>` : "";
        if (jr && Date.now() - jr > 6000) { jr = Date.now(); showLog(); }
        $("#ev").innerHTML = w.events.map(e => `<li><span class="soft">${date(e[0]).toLocaleTimeString()}</span> ${esc(e[1])}</li>`).join("");
      } catch { }
      setTimeout(tick, 2000);
    };
    setTimeout(tick);
    return `<h1>Workshop</h1><p class="soft" style="margin-top:8px">Updates every 2 seconds while this page is open.</p><dl id="w"></dl>
      <div class="row" style="margin-top:22px"><button id="test">Watch for 15 minutes</button><button id="pretend">Pretend something moved</button><button id="powertest">Power test (30 s)</button><button id="check">Check battery sensor</button><a class="btn" href="#review">Review bird detection</a><button id="journal">Show service log</button><button id="restart">Restart feeder program</button></div>
      <section id="cr"></section><div id="out" style="margin-top:16px"></div><section><h2>What it's been doing</h2><ul class="log" id="ev"></ul></section>`;
  },
  async review() {
    RV = await get("review"); setTimeout(drawReview);
    return `<a href="#workshop" class="btn">Back to the workshop</a><h1 style="margin-top:18px">Detection review</h1><p class="soft" style="margin-top:8px;max-width:60ch">What the models saw in each photo. A solid box counted as a bird. A dashed one was the best idea, but too weak to count. Marking Right or Wrong only keeps score. To fix a photo, tap it.</p><div id="rv"></div>`;
  },
  async gift() {
    const g = S.settings.gift;
    return `<h1>Write the welcome note</h1><p class="soft" style="margin-top:10px">It appears once on each phone or computer, the first time the app is opened. Leave it blank for no note.</p>
      <form id="gift" style="display:grid;gap:14px;margin-top:20px;max-width:560px"><label>Title<input type="text" name="title" maxlength="60" value="${esc(g.title)}"></label><label>Message<textarea name="message" rows="6">${esc(g.message)}</textarea></label><div class="row"><button class="main">Save note</button><button type="button" id="preview">Preview</button></div></form>
      <section><h2>Re-wrap the surprise</h2><p class="soft" style="max-width:52ch;margin:8px 0 14px">Makes every "New in the bird book" celebration play again. Do this last, after testing.</p><button id="rewrap">Re-wrap it</button></section>`;
  }
};
let jr = 0;      // when the service log was last refreshed, 0 when it's closed
async function showLog() { const r = await get("journal"), p = $("#out pre"); if (!jr) return; if (p) { p.textContent = r.text; } else $("#out").innerHTML = `<h2>Service log</h2><pre>${esc(r.text)}</pre>`; const e = $("#out pre"); e.scrollTop = e.scrollHeight; }
let RV = null, rf = "all";
function drawReview() {
  const { photos, tally, cutoff, names: n } = RV, kinds = { all: "All", bird: "Named", unknown: "Not sure", empty: "Nobody home", close: "Close calls" };
  const pick = { all: () => 1, bird: p => p.kind === "bird", unknown: p => p.kind === "unknown", empty: p => p.kind === "empty", close: p => Math.abs(p.why.score - cutoff) < .1 };
  const say = { bird: "Named birds", unknown: "Not sure", empty: "Nobody home" };
  $("#rv").innerHTML = `${tally.length ? `<div class="tally">${tally.map(t => `<span>${say[t.kind]}: <b>${Math.round(t.yes / (t.yes + t.no) * 100)}%</b> right, ${t.yes + t.no} checked</span>`).join("")}</div>` : ""}
    <div class="pick">${Object.entries(kinds).map(([k, l]) => `<button data-rf="${k}" aria-pressed="${rf === k}">${l} (${photos.filter(pick[k]).length})</button>`).join("")}</div>
    <div class="rgrid">${photos.filter(pick[rf]).map(p => { const b = p.why.box, hit = p.why.score >= cutoff; return `<article><button class="rpic" data-open="${p.visit}" aria-label="Open photo"><img loading="lazy" src="/view/${esc(p.file)}" alt="">${b ? `<i class="${hit ? "" : "weak"}" style="left:${b[0] * 100}%;top:${b[1] * 100}%;width:${(b[2] - b[0]) * 100}%;height:${(b[3] - b[1]) * 100}%"></i>` : ""}</button>
      <b>${esc(p.name || (p.kind === "empty" ? "Nobody home" : "Not sure who"))}${p.confirmed ? " (you said so)" : ""}</b><small>${short(p.taken)}, ${time(p.taken)}</small><small>${b ? `Bird here: ${Math.round(p.why.score * 100)}%, needs ${Math.round(cutoff * 100)}%` : "Saw nothing bird-like"}</small>${p.why.names?.length ? `<small>${p.why.names.map(g => `${esc(n[g[0]] || g[0])} ${Math.round(g[1] * 100)}%`).join(", ")}</small>` : ""}
      <div class="row"><button data-ok="1" data-p="${p.id}" aria-pressed="${p.verdict === 1}">Right</button><button data-ok="0" data-p="${p.id}" aria-pressed="${p.verdict === 0}">Wrong</button></div></article>`; }).join("") || "<p>Nothing here yet.</p>"}</div>`;
}
async function list(kind, fav) {
  const vs = shown = await get(fav ? "visits?fav=1&n=200" : `visits?kind=${encodeURIComponent(kind)}&n=200`);
  const empty = kind === "empty";
  return `<a href="#today" class="btn">Back</a><h1 style="margin-top:18px">${fav ? "Favourites" : empty ? "Nobody home" : "Who's this?"}</h1><p class="soft" style="margin-top:8px;max-width:52ch">${fav ? "Tap the heart on a photo to keep it here." : empty ? `Photos with no bird in them. They clear themselves after ${plural(S.settings.keep_empty_days, "day")}.` : ""}</p>${vs.length ? days(vs) : "<p style='margin-top:24px'>Nothing here yet.</p>"}`;
}
async function birdPage(id) {
  const b = birds.find(x => x.id === id); if (!b) return "<h1>That bird isn't in the book</h1>";
  const [vs, h] = await Promise.all([get(`visits?species=${encodeURIComponent(id)}&n=200`), get("hours/" + encodeURIComponent(id))]); shown = vs;
  const top = Math.max(...h, 1);
  return `<a href="#book" class="btn">Back to the book</a><div class="bird">
    <div class="stamp big ${b.visits ? "" : "empty"}">${b.visits ? `<img src="/thumb/${esc(b.photo)}" alt="">` : '<span class="blank"><svg><use href="#bird"/></svg></span>'}<b>${esc(b.name)}</b><small><span>${esc(b.sci)}</span></small></div>
    <div><p style="font-size:1.2rem;max-width:44ch">${esc(b.about)}</p>
    ${b.visits ? `<dl><dt>Visits</dt><dd>${b.visits}</dd><dt>First seen</dt><dd>${short(b.first)}</dd><dt>Last seen</dt><dd>${dayName(b.last)}, ${time(b.last)}</dd></dl>
    <section><h2>When it visits</h2><div class="bars" role="img" aria-label="Visits by hour">${h.slice(4, 23).map(n => `<i class="${n ? "" : "z"}" style="height:${n / top * 100}%"></i>`).join("")}</div><div class="axis"><span>4 am</span><span>1 pm</span><span>10 pm</span></div></section>` : "<p class='soft' style='margin-top:12px'>Hasn't visited yet.</p>"}
    <section><h2><label for="notes">Field notes</label></h2><textarea id="notes" data-bird="${esc(b.id)}" rows="3" placeholder="Nicknames, habits, favourite seeds" style="margin-top:10px">${esc(b.notes)}</textarea></section></div></div>${days(vs)}`;
}
const batt = () => S.battery ? `<span class="soft" style="white-space:nowrap">Battery ${S.battery.percent}%</span>` : "";
function chart(e) {
  const a = e[0][0], w = (e.at(-1)[0] - a) || 1, X = t => ((t - a) / w * 600).toFixed(1), pts = e.map(r => `${X(r[0])},${(150 - r[1] * 1.4).toFixed(1)}`);
  return `<svg class="chart" viewBox="0 0 600 160" preserveAspectRatio="none" role="img" aria-label="Battery charge over time"><path d="M0 10H600M0 80H600M0 150H600" stroke="var(--mist)" vector-effect="non-scaling-stroke"/><polyline points="${pts.join(" ")}" fill="none" stroke="var(--violet)" stroke-width="3" stroke-linejoin="round" vector-effect="non-scaling-stroke"/></svg><div class="axis"><span>${short(a)}</span><span>Lines mark 0, 50 and 100%</span><span>Now</span></div>`;
}

/* ---------- camera ---------- */
const idle = () => `<div><p>The camera only runs while someone is watching, to save battery.</p><button class="main" id="start">Start watching</button></div>`;
const LOOKS = { Everyday: { shutter: 0, gain: 0, ev: 0, fast: true, wb: "auto", contrast: 1, saturation: 1, sharpness: 1, brightness: 0 }, "Freeze wings": { shutter: 1000, gain: 0, ev: 0, fast: true }, "Gloomy day": { shutter: 0, gain: 0, ev: 1, fast: false, wb: "cloudy" }, "Backlit birds": { shutter: 0, gain: 0, ev: 1.3, fast: true } };
const CTL = [["ev", "Exposure", -3, 3, .1, v => (v > 0 ? "+" : "") + (+v).toFixed(1) + " EV", "Raise it when birds look dark against a bright sky."], ["shutter", "Shutter speed", 0, 8, 1, v => v ? "1/" + v : "Auto", "Faster freezes wings but needs more light."], ["gain", "ISO", 0, 16, .5, v => +v ? "≈ " + v * 100 : "Auto", "Higher is brighter and grainier."],
["distance_cm", "Focus distance", 8, 100, 1, v => v + " cm", ""], ["contrast", "Contrast", 0, 2.5, .05, v => (+v).toFixed(2), ""], ["saturation", "Colour", 0, 2.5, .05, v => (+v).toFixed(2), ""], ["sharpness", "Sharpness", 0, 6, .1, v => (+v).toFixed(1), ""], ["brightness", "Brightness", -.5, .5, .02, v => (+v).toFixed(2), ""]];
const SPEEDS = [0, 60, 125, 250, 500, 1000, 2000, 4000, 8000];
const speedIndex = us => us ? SPEEDS.reduce((b, s, i) => i && Math.abs(Math.log(1e6 / us / s)) < Math.abs(Math.log(1e6 / us / (SPEEDS[b] || 1e-9))) ? i : b, 1) : 0;
function camPanel() {
  const c = S.settings.camera, sel = (k, l, o) => `<div class="ctl"><label for="c-${k}">${l}</label><span></span><select id="c-${k}" data-cam="${k}" style="grid-column:1/-1">${Object.entries(o).map(([v, t]) => `<option value="${v}" ${c[k] === v ? "selected" : ""}>${t}</option>`).join("")}</select></div>`;
  return `<div class="pick">${Object.keys(LOOKS).map(k => `<button data-look="${k}" aria-pressed="${Object.entries(LOOKS[k]).every(([a, b]) => c[a] === b)}">${k}</button>`).join("")}</div><div class="cols" style="margin-top:14px">
    ${sel("focus", "Focus", { auto: "Automatic", manual: "Fixed distance" })}${sel("wb", "White balance", { auto: "Automatic", daylight: "Daylight", cloudy: "Cloudy", indoor: "Indoor", tungsten: "Tungsten", fluorescent: "Fluorescent" })}
    ${CTL.map(([k, l, a, b, s, f, h]) => { const v = k === "shutter" ? speedIndex(c.shutter) : c[k]; return `<div class="ctl" ${k === "distance_cm" && c.focus === "auto" ? "hidden" : ""}><label for="c-${k}">${l}</label><output>${f(k === "shutter" ? SPEEDS[v] : v)}</output><input type="range" id="c-${k}" data-cam="${k}" min="${a}" max="${b}" step="${s}" value="${v}">${h ? `<small>${h}</small>` : ""}</div>`; }).join("")}</div>`;
}
async function setCam(d, redraw) { S.settings = await post("settings", { camera: d }); if (redraw) $("#cam").innerHTML = camPanel(); else document.querySelectorAll("[data-look]").forEach(b => b.setAttribute("aria-pressed", Object.entries(LOOKS[b.dataset.look]).every(([k, v]) => S.settings.camera[k] === v))); }
function startLive() {
  const s = $("#stage"); s.innerHTML = "<p>Waking the camera…</p>"; $("#stop").hidden = false;
  const i = new Image(); i.id = "feed"; i.alt = "Live view of the feeder"; i.src = "/live.mjpg?" + Date.now(); s.append(i);
  i.onerror = stopLive;
  const limit = setTimeout(() => { if (i.isConnected) { stopLive(); toast("Live view paused to save battery"); } }, S.settings.live_minutes * 6e4); i.dataset.t = limit;
}
function stopLive() { const i = $("#feed"); if (i) { clearTimeout(+i.dataset.t); i.onerror = null; i.src = "data:,"; } if ($("#stage")) { $("#stage").innerHTML = idle(); $("#stop").hidden = true; } }

/* ---------- photo viewer ---------- */
let V = null, at = 0, picked = new Set(), guess = [];
const viewer = $("#viewer"), sheet = $("#sheet"), party = $("#party");
const cur = () => V.photos[at] || V.photos[0];
function openVisit(v, pid) {
  if (!v || !v.photos?.length) return viewer.close();
  if (V?.id !== v.id) picked = new Set();
  V = v; picked = new Set([...picked].filter(id => v.photos.some(p => p.id === id)));
  const i = shown.findIndex(x => x.id === v.id), title = v.name || (v.kind === "empty" ? "Nobody home" : "Who's this?"), n = names(), many = v.photos.length > 1;
  guess = v.kind === "unknown" ? v.guesses.filter(g => g[1] > .05).slice(0, 2).map(g => [g[0], n[g[0]] || g[0]]) : [];
  viewer.innerHTML = `<div class="vtop"><div style="flex:1"><h2>${esc(title)}</h2><small>${dayName(v.started)}, ${time(v.started)}<span id="count"></span></small></div>${shown.length > 1 ? `<button data-step="-1" ${i > 0 ? "" : "disabled"}>Newer</button><button data-step="1" ${i >= 0 && i < shown.length - 1 ? "" : "disabled"}>Older</button>` : ""}<button data-close aria-label="Close">✕</button></div>
    <div class="vmid"><div class="track" tabindex="0">${v.photos.map((p, k) => `<img ${k ? 'loading="lazy"' : ""} src="/view/${esc(p.file)}" alt="${esc(title)}, photo ${k + 1}">`).join("")}</div>
      ${many ? '<button class="arrow" data-turn="-1" aria-label="Previous photo">‹</button><button class="arrow next" data-turn="1" aria-label="Next photo">›</button>' : ""}</div>
    ${many ? `<div class="film">${v.photos.map((p, k) => `<span><button data-at="${k}" aria-label="Photo ${k + 1}"><img loading="lazy" src="/thumb/${esc(p.file)}" alt=""></button>${v.kind === "empty" ? "" : `<button class="tick" data-pick="${p.id}" aria-label="Pick photo ${k + 1}">✓</button>`}</span>`).join("")}</div>` : ""}
    <div class="vbot"><div class="row" id="acts"></div><div class="row"><button id="heart"></button>${v.kind === "bird" ? '<button data-v="cover">Use on stamp</button>' : ""}<button data-v="full">Full size</button><button class="danger" data-v="delete">Delete photo</button></div></div>`;
  if (!viewer.open) viewer.showModal();
  const t = $(".track", viewer), k = v.photos.findIndex(p => p.id === pid); at = k >= 0 ? k : v.photos.indexOf(best(v));
  t.scrollLeft = at * t.clientWidth;
  t.onscroll = () => { const k = Math.round(t.scrollLeft / (t.clientWidth || 1)); if (k !== at && V.photos[k]) { at = k; mark(); } };
  mark(); t.focus({ preventScroll: true });
}
function mark() {
  const p = cur(), v = V, many = v.photos.length > 1, n = picked.size, drop = v.photos.length - n;
  $("#heart").textContent = p.fav ? "♥ Favourite" : "♡ Favourite"; $("#heart").setAttribute("aria-pressed", !!p.fav);
  $("#count").textContent = many ? `, photo ${at + 1} of ${v.photos.length}` : "";
  viewer.querySelectorAll("[data-at]").forEach((b, k) => {
    b.setAttribute("aria-current", k === at); if (k !== at) return;
    const f = b.closest(".film"), s = b.parentNode; if (s.offsetLeft < f.scrollLeft || s.offsetLeft + s.offsetWidth > f.scrollLeft + f.clientWidth) f.scrollLeft = s.offsetLeft - f.clientWidth / 2;
  });
  viewer.querySelectorAll("[data-pick]").forEach(b => b.setAttribute("aria-pressed", picked.has(+b.dataset.pick)));
  const hint = many && !n ? "<small>Tick the photos you like best to keep only those.</small>" : "", none = '<button data-v="empty">No bird here</button>';
  $("#acts").innerHTML = v.kind === "bird" ? `${v.confirmed && !n ? "" : `<button class="main" data-v="keep">${n ? `Keep ${n}${drop ? `, delete the other ${drop}` : ""}` : many ? `Keep all ${v.photos.length}` : "Keep it"}</button>`}<button data-v="name">${v.confirmed ? "Change bird" : "Different bird"}</button>${v.confirmed ? "" : none + hint}`
    : `${guess.map(g => `<button class="main" data-name="${esc(g[0])}">${esc(g[1])}?</button>`).join("")}<button ${v.kind === "empty" || guess.length ? "" : 'class="main"'} data-v="name">${guess.length ? "Someone else" : "Name this bird"}</button>${v.kind === "empty" ? "" : none + (n ? `<small>Naming it keeps ${n} and deletes the other ${drop}.</small>` : hint)}`;
}
const flip = d => { const t = $(".track", viewer), k = at + d; if (V.photos[k]) t.scrollTo({ left: k * t.clientWidth, behavior: Math.abs(d) > 1 ? "instant" : "smooth" }); };
const sureDrop = () => { const n = picked.size, drop = V.photos.length - n; return !n || !drop || confirm(`Keep ${plural(n, "photo")} and delete the other ${drop}?`); };
function step(d) { const i = shown.findIndex(x => x.id === V.id) + d; if (shown[i]) openVisit(shown[i]); }
let dirty = false;
function changed(v, msg) { dirty = true; const i = shown.findIndex(x => x.id === V.id); if (v?.id) { if (i >= 0) shown[i] = v; } else if (i >= 0) shown.splice(i, 1); if (msg) toast(msg); return i; }
async function nameIt(name) {
  const was = V.kind, go = sureDrop(); if (!go) return;
  const v = await post("visit/" + V.id, { species: name, ...(picked.size && { keep: [...picked] }) }); sheet.close(); picked = new Set();
  const i = changed(v, `Filed under ${v.name}`); birds = await get("species");
  // Working through the "Who's this?" pile: move straight to the next one.
  const next = was === "unknown" && shown.slice(i + 1).concat(shown.slice(0, i)).find(x => x.kind === "unknown");
  next ? openVisit(next) : was === "unknown" ? viewer.close() : openVisit(v);
  greet();
}
async function pickBird() {
  if (!birds.length) birds = await get("species");
  sheet.innerHTML = `<div class="row"><h2 class="grow">Which bird is it?</h2><button data-close>Cancel</button></div><input type="search" placeholder="Search, or type a new name" aria-label="Bird name" style="margin-top:12px"><ul></ul>`;
  const draw = () => { const t = $("input", sheet).value.trim(), f = birds.filter(b => b.name.toLowerCase().includes(t.toLowerCase())); $("ul", sheet).innerHTML = f.map(b => `<li><button data-name="${esc(b.id)}">${b.photo ? `<img src="/thumb/${esc(b.photo)}" alt="">` : '<svg><use href="#bird"/></svg>'}${esc(b.name)}</button></li>`).join("") + (t && !f.some(b => b.name.toLowerCase() === t.toLowerCase()) ? `<li><button data-name="${esc(t)}">Add “${esc(t)}”</button></li>` : ""); };
  $("input", sheet).oninput = draw; draw(); sheet.showModal();
}

/* ---------- celebrations ---------- */
function seeds() { for (let i = 0; i < 70; i++) { const s = document.createElement("i"); s.className = "seed"; s.style.cssText = `left:${Math.random() * 100}%;--x:${Math.random() * 120 - 60}px;background:${["#F5B62E", "#fff", "#8E6BE0", "#C98A4B"][i % 4]};animation-duration:${2 + Math.random() * 2.5}s;animation-delay:${Math.random() * .9}s`; party.append(s); setTimeout(() => s.remove(), 6000); } }
function greet() {
  const b = birds.find(b => b.visits && !b.greeted); if (!b || party.open || viewer.open) return;
  party.innerHTML = `<h1>New in the bird book</h1><div class="stamp big"><img src="/thumb/${esc(b.photo)}" alt=""><b>${esc(b.name)}</b><small><span>First seen ${short(b.first)}</span></small></div><p>${esc(b.about)}</p><button class="main" data-greeted="${esc(b.id)}">Add to the book</button>`;
  party.showModal(); seeds();
}
function welcome(g, preview) {
  if (!g.title && !g.message) return false; const k = "note:" + g.title + g.message; if (!preview && recall(k)) return false;
  party.innerHTML = `<h1>${esc(g.title)}</h1><p>${esc(g.message)}</p><button class="main" data-close>Open the bird book</button>`; party.showModal(); seeds(); if (!preview) keep(k, "1"); return true;
}

/* ---------- wiring ---------- */
async function show() {
  const my = ++turn; if (leave) { stopLive(); leave(); leave = null; }
  const [path, qs] = (location.hash.slice(1) || "today").split("?"), [page, rest] = path.split("/"), fn = pages[page] ? page : "today";
  document.querySelectorAll("nav a").forEach(a => a.hash === "#" + fn ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"));
  try {
    S = await get("status"); if (!birds.length) birds = await get("species");
    const html = await pages[fn](rest, new URLSearchParams(qs)); if (my !== turn) return;
    main.innerHTML = html;
    if (!welcome(S.settings.gift) && !["gift", "live", "workshop", "review"].includes(fn)) greet();
  } catch (e) {
    if (my !== turn) return; console.error(e);
    main.innerHTML = `<h1>Can't reach the feeder</h1><p style="margin:12px 0 18px;max-width:46ch">Check that this device is on the home WiFi. The feeder also switches its WiFi off late at night, and stops when its battery is empty.</p><button class="main" id="retry">Try again</button>`;
  }
}
const guard = f => async e => { try { await f(e); } catch (x) { console.error(x); toast(x.message === "Failed to fetch" ? "Lost the feeder. Check the WiFi and try again." : x.message); } };
document.addEventListener("click", guard(async e => {
  const b = e.target.closest("button"); if (!b) return; const d = b.dataset;
  if (d.go) location.hash = d.go;
  else if (d.rf) { rf = d.rf; drawReview(); }
  else if (d.open) { const v = await get("visit/" + d.open); shown = [v]; openVisit(v); }
  else if (d.ok) { const p = RV.photos.find(x => x.id == d.p), to = p.verdict === +d.ok ? null : +d.ok; await post("photo/" + p.id, { verdict: to }); RV = await get("review"); const y = scrollY; drawReview(); scrollTo(0, y); }
  else if (d.visit) openVisit(shown.find(v => v.id == d.visit));
  else if ("close" in d) b.closest("dialog").close();
  else if (d.step) step(+d.step);
  else if (d.turn) flip(+d.turn);
  else if (d.at) flip(+d.at - at);
  else if (d.pick) { const id = +d.pick; picked.has(id) ? picked.delete(id) : picked.add(id); mark(); }
  else if (d.name) await nameIt(d.name);
  else if (d.greeted) { await post("species/" + d.greeted, { greeted: true }); birds.find(x => x.id === d.greeted).greeted = 1; party.close(); greet(); }
  else if (d.look) await setCam(LOOKS[d.look], true);
  else if (d.v) {
    const p = cur();
    if (d.v === "name") await pickBird();
    else if (d.v === "full") window.open("/photo/" + p.file);
    else if (d.v === "keep") {
      if (!sureDrop()) return;
      const v = await post("visit/" + V.id, picked.size ? { keep: [...picked] } : { confirm: true }); picked = new Set();
      const i = changed(v, `Kept in the bird book under ${v.name}`), next = shown.slice(i + 1).find(x => x.kind === "bird" && !x.confirmed); next ? openVisit(next) : viewer.close();
    }
    else if (d.v === "cover") { await post("photo/" + p.id, { cover: true }); dirty = true; toast("On the stamp"); }
    else if (d.v === "empty") { const next = shown[shown.findIndex(x => x.id === V.id) + 1]; await post("visit/" + V.id, { kind: "empty" }); changed(null, "Moved to Nobody home"); next ? openVisit(next) : viewer.close(); }
    else if (d.v === "delete" && confirm("Delete this photo for good?")) { const v = await post("photo/" + p.id, { delete: true }); changed(v, "Photo deleted"); v.id ? openVisit(v) : viewer.close(); }
  }
  else if (b.id === "heart") { const p = cur(), v = await post("photo/" + p.id, { fav: !p.fav }); changed(v); V = v; mark(); }
  else if (b.id === "retry") show();
  else if (b.id === "start") startLive();
  else if (b.id === "stop") stopLive();
  else if (b.id === "snap") { b.disabled = true; b.textContent = "Taking it…"; try { const v = await post("snap"); shown = [v]; openVisit(v); } finally { b.disabled = false; b.textContent = "Take a photo"; } }
  else if (b.id === "more") { const old = shown.filter(v => v.kind === "bird"), v = await get(`visits?n=80&before=${old.at(-1).started}`); shown.push(...v); $("#days").innerHTML = days(old.concat(v)); if (v.length < 80) b.remove(); }
  else if (b.id === "test") { await post("test"); toast("Watching for 15 minutes. Photos without a bird go to Nobody home."); }
  else if (b.id === "pretend") { await post("pretend"); toast("Taking photos now, whatever the time"); }
  else if (b.id === "check") { b.disabled = true; jr = 0; try { const r = await post("check"); $("#out").innerHTML = `<h2>Battery sensor</h2><ul class="log">${r.map(x => `<li>${x.ok ? "✓" : "✗"} ${esc(x.text)}</li>`).join("")}</ul>`; } finally { b.disabled = false; } }
  else if (b.id === "journal") { jr = Date.now(); $("#out").innerHTML = ""; await showLog(); }
  else if (b.id === "powertest") { if (confirm("This works the Pi hard for 30 seconds and may make it restart. Go ahead?")) { await post("powertest"); toast("Power test started. Watch the list below."); } }
  else if (b.id === "restart") { await post("restart"); toast("Restarting. Give it 20 seconds."); }
  else if (b.id === "rewrap") { await post("rewrap"); birds = []; toast("Wrapped. Close the app now, or you'll open it again."); }
  else if (b.id === "preview") { const f = $("#gift"); welcome({ title: f.elements.title.value, message: f.elements.message.value }, true); }
}));
document.addEventListener("input", e => { const k = e.target.dataset.cam; if (k && e.target.type === "range") { const c = CTL.find(c => c[0] === k); e.target.parentNode.querySelector("output").textContent = c[5](k === "shutter" ? SPEEDS[e.target.value] : e.target.value); } });
document.addEventListener("change", guard(async e => {
  const t = e.target, d = t.dataset;
  if (d.set) { S.settings = await post("settings", { [d.set]: t.checked }); toast("Saved"); }
  else if (d.cam) { let v = t.type === "range" ? +t.value : t.value; if (d.cam === "shutter") v = v ? Math.round(1e6 / SPEEDS[v]) : 0; await setCam({ [d.cam]: v }, t.tagName === "SELECT"); }
  else if (d.bird) { await post("species/" + d.bird, { notes: t.value }); birds.find(b => b.id === d.bird).notes = t.value; toast("Notes saved"); }
}));
document.addEventListener("submit", guard(async e => { e.preventDefault(); const f = e.target.elements; S.settings = await post("settings", { gift: { title: f.title.value, message: f.message.value } }); toast("Note saved"); }));
viewer.addEventListener("close", () => { if (dirty) { dirty = false; birds = []; const y = scrollY; show().then(() => scrollTo(0, y)); } });
document.addEventListener("keydown", e => { if (!viewer.open || sheet.open) return; const n = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0; if (n) { e.preventDefault(); V.photos[at + n] ? flip(n) : step(n); } });
document.addEventListener("visibilitychange", () => { if (document.hidden) stopLive(); });
addEventListener("hashchange", () => { [viewer, sheet].forEach(d => d.open && d.close()); scrollTo(0, 0); show(); });
show();
