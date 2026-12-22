"use strict";
const $ = (s, r = document) => r.querySelector(s), main = $("#main");
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const get = async p => { const r = await fetch("/api/" + p); if (!r.ok) throw Error((await r.json()).error); return r.json(); };
const post = async (p, d = {}) => { const r = await fetch("/api/" + p, { method: "POST", headers: { "X-Feeder": "1" }, body: JSON.stringify(d) }); const j = await r.json(); if (!r.ok) throw Error(j.error); return j; };
const toastEl = $("#toast");
// Lives inside whichever window is on top, otherwise its Undo button couldn't be pressed.
const seat = () => { const d = [...document.querySelectorAll("dialog[open]")].pop() || document.body; if (toastEl.parentNode !== d) d.append(toastEl); };
const toast = (m, undo) => { toastEl.innerHTML = esc(m) + (undo ? ` <button data-undo="${+undo}">Undo</button>` : ""); seat(); toastEl.classList.add("on"); clearTimeout(toast.t); toast.t = setTimeout(() => toastEl.classList.remove("on"), undo ? 8000 : 3400); };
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

/* ---------- selecting several visits ---------- */
const sel = new Set(); let picking = false, lastSel = null, drag = null, dragged = false;
const bar = $("#bar"), tiles = () => [...main.querySelectorAll(".tile[data-visit]")];
function drawSel() {
  document.body.classList.toggle("picking", picking); bar.hidden = !picking;
  tiles().forEach(t => t.setAttribute("aria-pressed", sel.has(+t.dataset.visit)));
  if (picking) bar.innerHTML = `<b>${sel.size ? plural(sel.size, "visit") + " selected" : "Tap visits to select them"}</b><button data-all>Select all</button>${sel.size ? '<button class="main" data-bulk="keep">Keep</button><button data-bulk="name">Name</button><button data-bulk="empty">No bird</button><button class="danger" data-bulk="delete">Delete</button>' : ""}<button data-donesel>Done</button>`;
}
function endSel() { sel.clear(); picking = false; lastSel = null; drawSel(); }
function toggleSel(id, range) {
  const ids = tiles().map(t => +t.dataset.visit);
  if (range && lastSel !== null) { const [a, b] = [ids.indexOf(lastSel), ids.indexOf(id)].sort((x, y) => x - y); ids.slice(Math.max(0, a), b + 1).forEach(i => sel.add(i)); }
  else sel.has(id) ? sel.delete(id) : sel.add(id);
  lastSel = id; drawSel();
}
async function bulk(what, species) {
  const n = sel.size, x = await post("bulk", { visits: [...sel], do: what, species }), y = scrollY; endSel(); birds = []; await show(); scrollTo(0, y);
  toast({ delete: `Deleted ${plural(n, "visit")}`, empty: `Moved ${plural(n, "visit")} to Nobody home`, keep: `Kept ${plural(n, "visit")}`, name: `Named ${plural(n, "visit")}` }[what], x.undo);
}
// Drag a box with the mouse, like in a file explorer. Touch screens use the Select button, so scrolling still works.
main.addEventListener("dragstart", e => e.preventDefault());
document.addEventListener("pointerdown", e => { if (e.pointerType === "mouse" && e.button === 0 && !document.querySelector("dialog[open]") && tiles().length && !e.target.closest("nav,#bar,input,textarea,select,a,button:not(.tile)")) drag = { x: e.pageX, y: e.pageY, keep: e.ctrlKey || e.shiftKey || picking ? new Set(sel) : new Set() }; });
document.addEventListener("pointermove", e => {
  if (!drag) return; const w = e.pageX - drag.x, h = e.pageY - drag.y;
  if (!drag.box) { if (Math.hypot(w, h) < 8) return; drag.box = document.createElement("div"); drag.box.id = "lasso"; document.body.append(drag.box); picking = true; getSelection().removeAllRanges(); document.body.classList.add("lassoing"); }
  const l = Math.min(drag.x, e.pageX), t = Math.min(drag.y, e.pageY); drag.box.style.cssText = `left:${l}px;top:${t}px;width:${Math.abs(w)}px;height:${Math.abs(h)}px`;
  sel.clear(); drag.keep.forEach(i => sel.add(i));
  tiles().forEach(el => { const b = el.getBoundingClientRect(), x = b.left + scrollX, y = b.top + scrollY; if (x < l + Math.abs(w) && x + b.width > l && y < t + Math.abs(h) && y + b.height > t) sel.add(+el.dataset.visit); });
  drawSel();
});
const endDrag = () => { if (drag?.box) { drag.box.remove(); document.body.classList.remove("lassoing"); dragged = true; setTimeout(() => dragged = false); if (!sel.size) endSel(); } drag = null; };
document.addEventListener("pointerup", endDrag); document.addEventListener("pointercancel", endDrag);

/* ---------- pages ---------- */
const pages = {
  async today(rest, q) {
    let on = true; const was = JSON.stringify([S.news, S.waiting]); leave = () => on = false;
    const look = async () => {      // new birds appear by themselves
      if (!on) return;
      if (!document.hidden && !viewer.open && !party.open && !sheet.open && !picking && !drag) try {
        const n = await get("status"); if (!on) return;
        if (JSON.stringify([n.news, n.waiting]) !== was && !viewer.open && !picking && !drag) { const y = scrollY; await show(); return scrollTo(0, y); }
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
      <div class="row" style="margin-top:30px">${vs.length === 80 ? '<button id="more">Show earlier days</button>' : ""}<button data-select>Select several</button><a class="btn" href="#today?fav=1">Favourites</a><a class="btn" href="#today?kind=empty">Nobody home (${S.counts.empty || 0})</a></div>`;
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
    const b = S.battery; setTimeout(() => loadPlots(+recall("hours") || 24));
    return `<h1>Feeder</h1>
      ${b ? `<div class="batt"><div class="cell ${b.percent < 15 ? "low" : ""}"><i style="width:${Math.max(4, b.percent)}%"></i></div><div><strong>${b.percent}%</strong><br><span class="soft">${b.volts.toFixed(2)} V</span></div><div><strong>${Math.max(0, b.solar).toFixed(2)} V</strong><br><span class="soft">from the solar panels</span></div></div>${S.resting ? "<p style='margin-top:12px'>The battery is low, so the feeder has paused photos until the sun is back.</p>" : ""}` : `<p style="margin-top:14px">No battery reading right now. Photos still work.</p>`}
      <section><h2>Power history</h2><div class="pick" id="range">${RANGES.map(([h, l]) => `<button data-hours="${h}">${l}</button>`).join("")}</div><div id="plots"></div></section>
      <section><h2>Settings</h2>
      <label class="switch"><span><b>Watch for birds</b><br><span class="soft">Takes photos when something lands, during daylight.</span></span><input type="checkbox" data-set="watching" ${S.settings.watching ? "checked" : ""}></label>
      <label class="switch"><span><b>Late-night sleep</b><br><span class="soft">Turns WiFi off from 11 pm until just before sunrise to save battery. The feeder can't be reached during that time.</span></span><input type="checkbox" data-set="night_wifi_off" ${S.settings.night_wifi_off ? "checked" : ""}></label>
      </section>
      ${S.daylight ? "" : `<section><h2>Try the motion sensor</h2><p class="soft" style="margin:8px 0 14px;max-width:52ch">After dark the feeder ignores movement. This makes it watch for 15 minutes anyway. Photos without a bird go to Nobody home, at the bottom of Today.</p><button id="test">Watch for 15 minutes</button></section>`}
      <section><h2>Details</h2><dl><dt>Last visitor</dt><dd>${S.last ? `${dayName(S.last)}, ${time(S.last)}` : "None yet"}</dd><dt>Daylight</dt><dd>${time(S.sunrise)} to ${time(S.sunset)}</dd><dt>Photos</dt><dd>${S.photos.toLocaleString()}</dd><dt>Space left</dt><dd>${S.free_gb} GB</dd></dl>${hasNote(S.settings.gift) ? '<button id="again" style="margin-top:18px">Open my present again</button>' : ""}</section>`;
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
    return `<h1>Write the welcome note</h1><p class="soft" style="margin-top:10px">The first time the app is opened on a phone or computer, a present appears. Inside is this note and the birds collected so far. Leave the title and message blank for no present.</p>
      <form id="gift" style="display:grid;gap:14px;margin-top:20px;max-width:560px"><label>Name on the gift tag<input type="text" name="to" maxlength="30" value="${esc(g.to)}"></label><label>Title<input type="text" name="title" maxlength="60" placeholder="Merry Christmas!" value="${esc(g.title)}"></label><label>Message<textarea name="message" rows="6">${esc(g.message)}</textarea></label><label>Signed<input type="text" name="sign" maxlength="60" value="${esc(g.sign)}"></label><div class="row"><button class="main">Save note</button><button type="button" id="preview">Preview</button></div></form>
      <section><h2>Re-wrap the surprise</h2><p class="soft" style="max-width:52ch;margin:8px 0 14px">For after testing. The present will show again on this device, and every new-bird celebration resets.</p><button id="rewrap">Re-wrap it</button></section>`;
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
  return `<div class="row"><a href="#today" class="btn">Back</a>${vs.length ? "<button data-select>Select several</button>" : ""}</div><h1 style="margin-top:18px">${fav ? "Favourites" : empty ? "Nobody home" : "Who's this?"}</h1><p class="soft" style="margin-top:8px;max-width:52ch">${fav ? "Tap the heart on a photo to keep it here." : empty ? `Photos with no bird in them. They clear themselves after ${plural(S.settings.keep_empty_days, "day")}.` : ""}</p>${vs.length ? days(vs) : "<p style='margin-top:24px'>Nothing here yet.</p>"}`;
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
const RANGES = [[6, "6 hours"], [24, "24 hours"], [72, "3 days"], [168, "Week"], [720, "Month"]];
async function loadPlots(h) {
  keep("hours", h); document.querySelectorAll("[data-hours]").forEach(b => b.setAttribute("aria-pressed", +b.dataset.hours === h));
  const d = await get("energy?hours=" + h), box = $("#plots"); if (!box) return;
  if (d.points.length < 2) { box.innerHTML = `<p style="margin-top:16px">Not enough readings in this stretch yet. The feeder takes one every 5 minutes.</p>`; return; }
  const top = Math.max(1, Math.ceil(Math.max(...d.points.map(p => p[3])) + .3)), hi = d.points.reduce((a, p) => p[3] > a[3] ? p : a);
  box.innerHTML = `<div class="readout" id="read"></div>${plot("Battery charge", d, 1, 100, [0, 50, 100], "%")}${plot("Solar panel voltage", d, 3, top, top > 3 ? [0, Math.round(top / 2), top] : [...Array(top + 1).keys()], " V")}<p class="soft" style="margin-top:10px">Highest solar reading here: ${hi[3].toFixed(2)} V, ${stamp(hi[0], h)}. Voltage shows when there's light on the panels, not how much power they deliver.</p>`;
  const rest = d.points.at(-1), svgs = [...box.querySelectorAll("svg")], read = $("#read");
  const at = p => { const x = (p[0] - d.from) / (d.to - d.from) * 1000; read.innerHTML = `<b>${stamp(p[0], h)}</b><span><i style="background:var(--violet)"></i>Battery ${p[1]}% (${p[2].toFixed(2)} V)</span><span><i style="background:#B87400"></i>Solar ${p[3].toFixed(2)} V</span>`; svgs.forEach((s, k) => { $(".cur", s).setAttribute("transform", `translate(${x})`); const dot = s.parentNode.querySelector(".dot"); dot.style.left = x / 10 + "%"; dot.style.top = (1 - (k ? p[3] / top : p[1] / 100)) * 100 + "%"; }); };
  at(rest);
  svgs.forEach(s => {
    const go = e => { const b = s.getBoundingClientRect(), t = d.from + Math.min(1, Math.max(0, (e.clientX - b.left) / b.width)) * (d.to - d.from); at(d.points.reduce((a, p) => Math.abs(p[0] - t) < Math.abs(a[0] - t) ? p : a)); };
    s.onpointermove = go; s.onpointerdown = go; s.onpointerleave = e => { if (e.pointerType === "mouse") at(rest); };
  });
}
const stamp = (t, h) => (h <= 24 && dayKey(t) === new Date().toDateString() ? "" : date(t).toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" }) + ", ") + time(t);
function plot(title, d, k, top, ticks, unit) {
  const w = d.to - d.from, X = t => ((t - d.from) / w * 1000).toFixed(1), Y = v => (200 - Math.min(1, v / top) * 200).toFixed(1), runs = [[]];
  // A gap in the readings means the feeder was off, so leave a gap in the line.
  d.points.forEach((p, i) => { if (i && p[0] - d.points[i - 1][0] > Math.max(1500, d.step * 2.5)) runs.push([]); runs.at(-1).push(p); });
  const c = k === 1 ? "var(--violet)" : "#B87400", path = q => q.map((p, i) => `${i ? "L" : "M"}${X(p[0])} ${Y(p[k])}`).join("") + (q.length === 1 ? "h2" : "");
  const hrs = w / 3600, stepH = hrs <= 6 ? 1 : hrs <= 24 ? 4 : hrs <= 72 ? 12 : hrs <= 168 ? 24 : 120, marks = []; const s0 = date(d.from); s0.setMinutes(0, 0, 0); if (stepH > 1) s0.setHours(0);
  for (let t = +s0 / 1000; t < d.to; t += stepH * 3600) if (t > d.from + w * .03 && t < d.to - w * .03) marks.push(t);
  const lab = t => stepH >= 24 ? date(t).toLocaleDateString([], hrs > 200 ? { month: "short", day: "numeric" } : { weekday: "short" }) : date(t).toLocaleTimeString([], { hour: "numeric" }) + (stepH === 12 && date(t).getHours() === 0 ? "" : "");
  const day = stepH === 12 ? t => date(t).getHours() < 6 ? date(t).toLocaleDateString([], { weekday: "short" }) : lab(t) : lab;
  return `<h3>${title}</h3><div class="plot"><div class="ys">${ticks.map(v => `<span style="top:${100 - v / top * 100}%">${v}${unit}</span>`).join("")}</div><div class="area"><svg viewBox="0 0 1000 200" preserveAspectRatio="none" role="img" aria-label="${title} over time">${ticks.map(v => `<path d="M0 ${Y(v)}H1000" stroke="var(--mist)" vector-effect="non-scaling-stroke"/>`).join("")}${marks.map(t => `<path d="M${X(t)} 0V200" stroke="var(--mist)" vector-effect="non-scaling-stroke"/>`).join("")}
    ${runs.map(q => `<path d="${path(q)}L${X(q.at(-1)[0])} 200L${X(q[0][0])} 200Z" fill="${c}" opacity=".12"/><path d="${path(q)}" fill="none" stroke="${c}" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke"/>`).join("")}<g class="cur"><path d="M0 0V200" stroke="var(--ink)" stroke-width="1" vector-effect="non-scaling-stroke"/></g></svg><i class="dot" style="background:${c}"></i>
    <div class="xs">${marks.map(t => `<span style="left:${(t - d.from) / w * 100}%">${day(t)}</span>`).join("")}</div></div></div>`;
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
    <div class="vbot"><div class="row" id="acts"></div><div class="row"><button id="heart"></button>${v.kind === "bird" ? '<button data-v="cover">Use on stamp</button>' : ""}<button data-v="full">Full size</button><span id="del"></span></div></div>`;
  if (!viewer.open) viewer.showModal(); seat();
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
  $("#del").innerHTML = n ? `<button class="danger" data-v="drop">Delete ${n} ticked</button>` : `<button class="danger" data-v="delete">Delete photo</button>`;
  const hint = many && !n ? "<small>Tick photos to keep or delete just those.</small>" : "", none = '<button data-v="empty">No bird here</button>';
  $("#acts").innerHTML = v.kind === "bird" ? `${v.confirmed && !n ? "" : `<button class="main" data-v="keep">${n ? `Keep ${n}${drop ? `, delete the other ${drop}` : ""}` : many ? `Keep all ${v.photos.length}` : "Keep it"}</button>`}<button data-v="name">${v.confirmed ? "Change bird" : "Different bird"}</button>${v.confirmed ? "" : none + hint}`
    : `${guess.map(g => `<button class="main" data-name="${esc(g[0])}">${esc(g[1])}?</button>`).join("")}<button ${v.kind === "empty" || guess.length ? "" : 'class="main"'} data-v="name">${guess.length ? "Someone else" : "Name this bird"}</button>${v.kind === "empty" ? "" : none + (n ? `<small>Naming it keeps ${n} and deletes the other ${drop}.</small>` : hint)}`;
}
const flip = d => { const t = $(".track", viewer), k = at + d; if (V.photos[k]) t.scrollTo({ left: k * t.clientWidth, behavior: Math.abs(d) > 1 ? "instant" : "smooth" }); };
function step(d) { const i = shown.findIndex(x => x.id === V.id) + d; if (shown[i]) openVisit(shown[i]); }
let dirty = false;
function changed(v, msg, undo) { dirty = true; const i = shown.findIndex(x => x.id === V.id); if (v?.id) { if (i >= 0) shown[i] = v; } else if (i >= 0) shown.splice(i, 1); if (msg) toast(msg, undo); return i; }
async function nameIt(name) {
  const was = V.kind, drop = picked.size ? V.photos.length - picked.size : 0, v = await post("visit/" + V.id, { species: name, ...(picked.size && { keep: [...picked] }) }); sheet.close(); picked = new Set();
  const i = changed(v, `Filed under ${v.name}${drop ? `, ${plural(drop, "photo")} deleted` : ""}`, v.undo); birds = await get("species");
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
const chick = `<svg class="chick" viewBox="0 0 120 112" aria-hidden="true"><path d="M88 66 119 50 114 66 90 80Z" fill="#4A4458"/><ellipse cx="60" cy="66" rx="39" ry="35" fill="#F1ECE4"/><path d="M27 78Q60 100 94 76Q86 102 60 102T27 78Z" fill="#EBC79B"/><path d="M22 54Q22 16 57 16T93 54Q76 44 58 46T22 54Z" fill="#2B2632"/><path d="M28 70Q40 64 52 71Q50 84 39 84T28 70Z" fill="#2B2632"/><circle cx="41" cy="54" r="5.500" fill="#120F18"/><circle cx="42.800" cy="52" r="1.900" fill="#fff"/><ellipse cx="55" cy="63" rx="5" ry="3" fill="#F2A7A0" opacity=".7"/><path d="M24 58 9 63 25 67Z" fill="#E08A2E"/><path class="wing" d="M62 62Q90 54 97 72Q84 90 62 78Z" fill="#6B6478"/><path d="M50 100v10M67 100v10" stroke="#C97B28" stroke-width="3.500" stroke-linecap="round"/><path d="M32 25Q50-4 88 3Q80 14 84 27Z" fill="#CF3850"/><path d="M29 27Q56 13 86 29" stroke="#fff" stroke-width="8" stroke-linecap="round" fill="none"/><circle cx="91" cy="5" r="7" fill="#fff"/></svg>`;
const flyer = `<svg viewBox="0 0 90 90" aria-hidden="true"><path class="flap far" d="M58 54Q66 26 84 8Q80 36 70 56Z" fill="currentColor" opacity=".7"/><path d="M89 52 80 48Q73 42 65 47Q46 48 32 55L8 52 17 60 10 68 34 64Q54 70 70 61Q79 58 80 54Z" fill="currentColor"/><path class="flap" d="M62 53Q54 20 22 4Q24 34 38 58Z" fill="currentColor"/></svg>`;
const hasNote = g => g.title || g.message;
/* The reveal: a present in the snow, a flock bursting out, then her letter and the stamps she already has. */
function welcome(g, preview) {
  if (!hasNote(g)) return false; const k = "note:" + g.title + g.message; if (!preview && recall(k)) return false;
  const snow = Array.from({ length: 46 }, () => `<i style="left:${(Math.random() * 100).toFixed(1)}%;--s:${(3 + Math.random() * 6).toFixed(1)}px;--d:${(7 + Math.random() * 9).toFixed(1)}s;--w:${(-Math.random() * 16).toFixed(1)}s;--x:${(Math.random() * 80 - 40).toFixed(0)}px"></i>`).join("");
  party.className = "gift"; party.innerHTML = `<div class="snow">${snow}</div><button class="box" aria-label="Open the present"><span class="perch">${chick}</span><span class="bow"></span><span class="lid"></span><span class="base"></span>${g.to ? `<span class="tag">For ${esc(g.to)}</span>` : ""}</button><p class="tap">Tap to open</p>`;
  party.showModal(); $(".box", party).blur(); $(".box", party).onclick = () => unwrap(g, k, preview); return true;
}
function unwrap(g, k, preview) {
  const box = $(".box", party); if (box.classList.contains("open")) return; box.classList.add("open"); $(".tap", party).remove(); if (!preview) keep(k, "1");
  const calm = matchMedia("(prefers-reduced-motion:reduce)").matches;
  if (!calm) for (let i = 0; i < 16; i++) { const f = document.createElement("span"), a = -Math.PI * (.08 + .84 * i / 15), far = 60 + Math.random() * 40; f.className = "flock"; f.innerHTML = flyer; f.style.cssText = `--x:${(Math.cos(a) * far).toFixed(0)}vmax;--y:${(Math.sin(a) * far).toFixed(0)}vmax;--f:${Math.cos(a) > 0 ? 1 : -1};--p:${(-Math.random() * .5).toFixed(2)}s;--d:${(1.6 + Math.random()).toFixed(2)}s;--w:${(.25 + Math.random() * .5).toFixed(2)}s;color:${["#F5B62E", "#fff", "#B79BF2", "#E9A15B"][i % 4]}`; party.append(f); setTimeout(() => f.remove(), 3800); }
  setTimeout(() => {
    if (!party.open) return; box.remove();
    const got = birds.filter(b => b.visits).slice(0, 5), mid = (got.length - 1) / 2, d = document.createElement("div"); d.className = "letter";
    d.innerHTML = `<article>${g.title ? `<h1>${esc(g.title)}</h1>` : ""}<p>${esc(g.message)}</p>${g.sign ? `<p class="sign">${esc(g.sign)}</p>` : ""}<span class="sit">${chick}</span></article>
      ${got.length ? `<div class="fan">${got.map((b, i) => `<div class="stamp" style="--a:${((i - mid) * 5).toFixed(1)}deg;--w:${(.7 + i * .22).toFixed(2)}s"><img src="/thumb/${esc(b.photo)}" alt=""><b>${esc(b.name)}</b></div>`).join("")}</div><p class="have">You've already collected ${plural(birds.filter(b => b.visits).length, "bird")}.</p>` : ""}
      <button class="main" id="enter">Open your bird book</button>`;
    party.append(d); if (!calm) seeds(); $("#enter").focus({ preventScroll: true });
    $("#enter").onclick = guard(async () => { party.close(); if (!preview) { await post("greetall"); birds = []; location.hash === "#book" ? show() : location.hash = "book"; } });
  }, calm ? 0 : 1500);
}
party.addEventListener("close", () => { if (party.open) return; party.className = ""; party.innerHTML = ""; seat(); });

/* ---------- wiring ---------- */
async function show() {
  const my = ++turn; endSel(); if (leave) { stopLive(); leave(); leave = null; }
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
var guard = f => async e => { try { await f(e); } catch (x) { console.error(x); toast(x.message === "Failed to fetch" ? "Lost the feeder. Check the WiFi and try again." : x.message); } };
document.addEventListener("click", guard(async e => {
  if (dragged) return;
  const b = e.target.closest("button"); if (!b) return; const d = b.dataset;
  if (d.visit && (picking || e.ctrlKey || e.metaKey || e.shiftKey)) { picking = true; return toggleSel(+d.visit, e.shiftKey); }
  if ("select" in d) { picking = true; return drawSel(); }
  if ("donesel" in d) return endSel();
  if ("all" in d) { tiles().forEach(t => sel.add(+t.dataset.visit)); return drawSel(); }
  if (d.bulk) return d.bulk === "name" ? pickBird() : bulk(d.bulk);
  if (d.undo) { await post("undo/" + d.undo); toast("Put back"); const y = scrollY, id = viewer.open && V?.id; birds = []; await show(); scrollTo(0, y); if (id) { const v = await get("visit/" + id); if (v.id) openVisit(v, cur().id); } return; }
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
  else if (d.name) { if (picking && !viewer.open) { sheet.close(); await bulk("name", d.name); } else await nameIt(d.name); }
  else if (d.greeted) { await post("species/" + d.greeted, { greeted: true }); birds.find(x => x.id === d.greeted).greeted = 1; party.close(); greet(); }
  else if (d.look) await setCam(LOOKS[d.look], true);
  else if (d.v) {
    const p = cur();
    if (d.v === "name") await pickBird();
    else if (d.v === "full") window.open("/photo/" + p.file);
    else if (d.v === "keep") {
      const drop = picked.size ? V.photos.length - picked.size : 0;
      const v = await post("visit/" + V.id, picked.size ? { keep: [...picked] } : { confirm: true }); picked = new Set();
      const i = changed(v, `Kept under ${v.name}${drop ? `, ${plural(drop, "photo")} deleted` : ""}`, v.undo), next = shown.slice(i + 1).find(x => x.kind === "bird" && !x.confirmed); next ? openVisit(next) : viewer.close();
    }
    else if (d.v === "cover") { await post("photo/" + p.id, { cover: true }); dirty = true; toast("On the stamp"); }
    else if (d.v === "empty") { const next = shown[shown.findIndex(x => x.id === V.id) + 1]; await post("visit/" + V.id, { kind: "empty" }); changed(null, "Moved to Nobody home"); next ? openVisit(next) : viewer.close(); }
    else if (d.v === "delete" || d.v === "drop") {
      const many = d.v === "drop", near = V.photos[at + 1] || V.photos[at - 1], v = many ? await post("visit/" + V.id, { drop: [...picked] }) : await post("photo/" + p.id, { delete: true });
      const i = changed(v, many ? `${plural(picked.size, "photo")} deleted` : "Photo deleted", v.undo); picked = new Set();
      if (v.id) openVisit(v, near?.id); else shown[i] ? openVisit(shown[i]) : viewer.close();
    }
  }
  else if (d.hours) await loadPlots(+d.hours);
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
  else if (b.id === "rewrap") { await post("rewrap"); birds = []; try { Object.keys(localStorage).filter(k => k.startsWith("note:")).forEach(k => localStorage.removeItem(k)); } catch { } toast("Wrapped. Close the app now, or you'll open it again."); }
  else if (b.id === "preview") { const f = $("#gift"); const g = Object.fromEntries(["to", "title", "message", "sign"].map(k => [k, f.elements[k].value])); welcome(g, true) || toast("Write a title or message first"); }
  else if (b.id === "again") welcome(S.settings.gift, true);
}));
document.addEventListener("input", e => { const k = e.target.dataset.cam; if (k && e.target.type === "range") { const c = CTL.find(c => c[0] === k); e.target.parentNode.querySelector("output").textContent = c[5](k === "shutter" ? SPEEDS[e.target.value] : e.target.value); } });
document.addEventListener("change", guard(async e => {
  const t = e.target, d = t.dataset;
  if (d.set) { S.settings = await post("settings", { [d.set]: t.checked }); toast("Saved"); }
  else if (d.cam) { let v = t.type === "range" ? +t.value : t.value; if (d.cam === "shutter") v = v ? Math.round(1e6 / SPEEDS[v]) : 0; await setCam({ [d.cam]: v }, t.tagName === "SELECT"); }
  else if (d.bird) { await post("species/" + d.bird, { notes: t.value }); birds.find(b => b.id === d.bird).notes = t.value; toast("Notes saved"); }
}));
document.addEventListener("submit", guard(async e => { e.preventDefault(); const f = e.target.elements; S.settings = await post("settings", { gift: Object.fromEntries(["to", "title", "message", "sign"].map(k => [k, f[k].value])) }); toast("Note saved"); }));
viewer.addEventListener("close", () => { seat(); if (dirty) { dirty = false; birds = []; const y = scrollY; show().then(() => scrollTo(0, y)); } });
document.addEventListener("keydown", e => {
  if (document.querySelector("dialog[open]") || /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return;
  if (e.key === "Escape" && picking) endSel();
  else if (e.key === "Delete" && sel.size) bulk("delete").catch(x => toast(x.message));
  else if (e.key === "a" && (e.ctrlKey || e.metaKey) && tiles().length) { e.preventDefault(); picking = true; tiles().forEach(t => sel.add(+t.dataset.visit)); drawSel(); }
});
document.addEventListener("keydown", e => { if (viewer.open && !sheet.open && e.key === "Delete") $('[data-v="delete"]', viewer).click(); });
document.addEventListener("keydown", e => { if (!viewer.open || sheet.open) return; const n = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0; if (n) { e.preventDefault(); V.photos[at + n] ? flip(n) : step(n); } });
document.addEventListener("visibilitychange", () => { if (document.hidden) stopLive(); });
addEventListener("hashchange", () => { [viewer, sheet].forEach(d => d.open && d.close()); scrollTo(0, 0); show(); });
show();
