{
const $ = id => document.getElementById(id), P = Plume, root = document.documentElement;
const css = v => { const s = document.createElement("i"); s.style.color = `var(${v})`; document.body.append(s); const c = getComputedStyle(s).color; s.remove(); return c; };
const rgbOf = c => c.match(/[\d.]+/g).slice(0, 3).map(Number); // computed colours read "rgb(r, g, b)"
const fmt = d => new Date(d + "T00:00Z").toLocaleDateString("en-GB", {day: "numeric", month: "long", year: "numeric", timeZone: "UTC"});
const days = (a, b) => Math.round((Date.parse(b) - Date.parse(a)) / 864e5);
const plural = n => `${n} day${n === 1 ? "" : "s"}`;
const DIR = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"];
const WORD = {N: "north", E: "east", S: "south", W: "west"};
const dir = a => DIR[Math.round(a / 22.5) % 16];
const dirWord = a => ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"][Math.round(a / 45) % 8];
const n1 = x => x < 10 ? x.toFixed(1) : Math.round(x).toString();

// turbidity colours: pale = clear, dark brown = turbid (after the cmocean "turbid" map), log scale 1-60 FNU
const RAMP = [[233, 246, 171], [217, 206, 122], [200, 167, 85], [173, 131, 65], [138, 101, 59], [98, 74, 52], [34, 31, 27]];
const T0 = 1, T1 = 60, pos = f => Math.min(1, Math.max(0, Math.log(f / T0) / Math.log(T1 / T0)));
const ramp = p => { const i = Math.min(RAMP.length - 2, Math.floor(p * (RAMP.length - 1))), k = p * (RAMP.length - 1) - i; return RAMP[i].map((v, j) => Math.round(v + (RAMP[i + 1][j] - v) * k)); };

let S = [], PASS = new Map(), zones, cur = -1, scene, view = {k: 0, x: 0, y: 0}, hover = null, token = 0;
const st = {date: "2018-04-08", fc: 1.37, ft: 1.3, kind: "auto", ghost: false, view: innerWidth < 700 ? "turb" : "both"};

const get = async u => { const r = await fetch(u); if (!r.ok) throw Error(u + " " + r.status); return r; };
const file = async u => (await get("data/" + u)).blob();
const bitmap = async b => createImageBitmap(b, {colorSpaceConversion: "none", premultiplyAlpha: "none"});
// Pixel values of an 8-bit grey PNG, unpacked here and not through a canvas: some privacy browsers scramble what a canvas gives back.
const bytes = async blob => {
  const f = new Uint8Array(await blob.arrayBuffer()), v = new DataView(f.buffer), idat = []; let w = 0, h = 0;
  for (let p = 8; p < f.length;) {
    const n = v.getUint32(p), type = String.fromCharCode(...f.subarray(p + 4, p + 8));
    if (type === "IHDR") { w = v.getUint32(p + 8); h = v.getUint32(p + 12); if (f[p + 16] !== 8 || f[p + 17] !== 0 || f[p + 20] !== 0) throw Error("unexpected PNG type"); }
    if (type === "IDAT") idat.push(f.subarray(p + 8, p + 8 + n));
    p += n + 12;
  }
  if (w !== P.W || h !== P.H) throw Error("unexpected image size");
  const raw = new Uint8Array(await new Response(new Blob(idat).stream().pipeThrough(new DecompressionStream("deflate"))).arrayBuffer()), o = new Uint8Array(w * h);
  for (let y = 0, r = 0; y < h; y++) { // undo the row filters
    const kind = raw[r++], q = y * w;
    for (let x = 0; x < w; x++, r++) {
      const a = x ? o[q + x - 1] : 0, b = y ? o[q + x - w] : 0, c = x && y ? o[q + x - w - 1] : 0; let e = 0;
      if (kind === 1) e = a; else if (kind === 2) e = b; else if (kind === 3) e = (a + b) >> 1;
      else if (kind === 4) { const pa = Math.abs(b - c), pb = Math.abs(a - c), pc = Math.abs(a + b - 2 * c); e = pa <= pb && pa <= pc ? a : pb <= pc ? b : c; }
      o[q + x] = raw[r] + e;
    }
  }
  return o;
};
// outlines-YYYY.json = {date: {source: [ring, ...]}}: the full-resolution outlines, first point then steps, in tenths of a map cell
const years = new Map();
const outlines = y => { if (!years.has(y)) { const p = get(`data/outlines-${y}.json`).then(r => r.json()); p.catch(() => years.delete(y)); years.set(y, p); } return years.get(y); };
const ringPath = rings => { const q = new Path2D(); for (const r of rings) { let x = r[0], y = r[1]; q.moveTo(x / 10, y / 10); for (let i = 2; i < r.length; i += 2) q.lineTo((x += r[i]) / 10, (y += r[i + 1]) / 10); q.closePath(); } return q; };
const cache = new Map();
const load = i => {
  const d = S[i].date;
  if (!cache.has(d)) {
    const p = Promise.all([Promise.all([file(`turbidity/${d}.png`).then(bytes), file(`colour/${d}.webp`).then(bitmap)]), outlines(S[i].date.slice(0, 4))]).then(([[t, c], o]) => {
      const full = {}; for (const [k, r] of Object.entries(o[S[i].date] || {})) full[k] = ringPath(r); return {t, c, full}; });
    p.catch(() => cache.delete(d)); cache.set(d, p);
    if (cache.size > 5) cache.delete(cache.keys().next().value);
  } else { const p = cache.get(d); cache.delete(d); cache.set(d, p); }
  return cache.get(d);
};

const plumes = o => Object.keys(P.SRC).map(k => o[k]).filter(Boolean);
const factor = type => type === "clear" ? st.fc : st.ft;
const isDefault = () => st.fc === P.RULE.clear && st.ft === P.RULE.turbid && st.kind === "auto";
function infer(t, s, full) { // the plumes of one scene under the current rule
  const out = {};
  for (const k in P.SRC) {
    const e = s[k]; if (!e?.ok || e.bg == null) continue;
    const type = st.kind === "auto" ? (e.mouth >= e.bg ? "turbid" : "clear") : st.kind;
    const thr = P.threshold(e.bg, factor(type), type), r = P.mask(t, zones, k, thr, type);
    const m = P.metrics(r, k), path = new Path2D(), ed = P.edges(P.clean(r.m));
    for (let i = 0; i < ed.length; i += 4) { path.moveTo(ed[i], ed[i + 1]); path.lineTo(ed[i + 2], ed[i + 3]); }
    out[k] = {type, thr, path, ...m, low: type === "clear" ? e.mouth > thr : e.mouth < thr};
    if (isDefault() && e.full) Object.assign(out[k], {area: e.area, leaked: e.leaked, low: e.low, path: full[k] || new Path2D(), ...e.full}); // the untouched rule shows the full-resolution values, as in the results
    out[k].some = out[k].area >= .5; // smaller outlines are not counted as plumes
  }
  return out;
}

let layers = {};
function paint() { // turbidity and colour layers in map pixels
  const land = rgbOf(css("--land")), gap = rgbOf(css("--gap")), lut = Array.from({length: 256}, (_, b) => b ? ramp(pos(P.FNU[b])) : gap);
  const mk = f => { const c = document.createElement("canvas"); c.width = P.W; c.height = P.H; f(c.getContext("2d")); return c; };
  layers.turb = mk(x => { const im = x.createImageData(P.W, P.H), a = im.data; for (let i = 0; i < P.N; i++) { const c = zones[i] & 64 ? gap : zones[i] & 16 ? land : lut[scene.t[i]]; a[i * 4] = c[0]; a[i * 4 + 1] = c[1]; a[i * 4 + 2] = c[2]; a[i * 4 + 3] = 255; } x.putImageData(im, 0, 0); });
  const cover = mk(x => { const im = x.createImageData(P.W, P.H), a = im.data; for (let i = 0; i < P.N; i++) if (zones[i] & 80) { const c = zones[i] & 64 ? gap : land; a[i * 4] = c[0]; a[i * 4 + 1] = c[1]; a[i * 4 + 2] = c[2]; a[i * 4 + 3] = 255; } x.putImageData(im, 0, 0); });
  layers.colour = mk(x => { x.drawImage(scene.c, 0, 0, P.W, P.H); x.drawImage(cover, 0, 0); });
}

const cv = {colour: $("mc").querySelector("canvas"), turb: $("mt").querySelector("canvas")};
const box = () => (st.view === "colour" ? cv.colour : cv.turb).getBoundingClientRect();
function fit() { const b = box(), k = Math.min(b.width / P.W, b.height / P.H); view = {k, x: (b.width - P.W * k) / 2, y: (b.height - P.H * k) / 2, auto: true}; }
function clampView() {
  const b = box(), min = Math.min(b.width / P.W, b.height / P.H);
  if (view.k <= min) return fit();
  view.k = Math.min(view.k, 12); view.auto = false;
  for (const [a, L, n] of [["x", b.width, P.W], ["y", b.height, P.H]]) { const s = n * view.k; view[a] = s < L ? (L - s) / 2 : Math.min(0, Math.max(L - s, view[a])); }
}

let queued = false;
const draw = () => { if (!queued) { queued = true; requestAnimationFrame(() => { queued = false; render(); }); } };
function render() {
  if (!scene?.p) return;
  if (view.auto || !view.k) fit();
  for (const c of Object.values(cv)) c.style.touchAction = view.auto ? "pan-y" : "none"; // an unzoomed map lets a swipe scroll the page
  const pink = css("--hot"), ink = css("--ink"), bg = css("--bg"), dpr = devicePixelRatio || 1;
  for (const id of ["colour", "turb"]) {
    if (st.view !== "both" && st.view !== id) continue;
    const c = cv[id], b = c.getBoundingClientRect(), w = Math.round(b.width * dpr), h = Math.round(b.height * dpr);
    if (c.width !== w || c.height !== h) { c.width = w; c.height = h; }
    const x = c.getContext("2d"); x.setTransform(1, 0, 0, 1, 0, 0); x.clearRect(0, 0, w, h);
    const k = view.k, L = p => [view.x + p[0] * k, view.y + p[1] * k];
    x.setTransform(dpr * k, 0, 0, dpr * k, dpr * view.x, dpr * view.y); x.imageSmoothingEnabled = k < 2; x.imageSmoothingQuality = "high";
    x.drawImage(layers[id], 0, 0);
    x.lineCap = "round";
    const line = (path, col, lw, dash = []) => { x.setLineDash(dash.map(d => d / k)); x.lineWidth = lw / k; x.strokeStyle = col; x.stroke(path); x.setLineDash([]); };
    if (st.ghost && scene.ghost) for (const g of plumes(scene.ghost)) if (g.some) { line(g.path, "rgba(0,0,0,.55)", 3); x.lineCap = "butt"; line(g.path, "#fff", 1.8); x.lineCap = "round"; }
    for (const p of plumes(scene.p)) if (p.some) { line(p.path, "#fff", 4); line(p.path, "#d6007a", 2); }
    x.setTransform(dpr, 0, 0, dpr, 0, 0);
    const halo = (t, X, Y, size = 13, al = "left") => { x.font = `600 ${size}px "Instrument Sans",system-ui,sans-serif`; x.textAlign = al; x.lineJoin = "round"; x.lineWidth = 4; x.strokeStyle = bg; x.strokeText(t, X, Y); x.fillStyle = ink; x.fillText(t, X, Y); };
    const dot = (p, r, f) => { x.beginPath(); x.arc(p[0], p[1], r, 0, 7); x.fillStyle = f; x.fill(); x.lineWidth = 2; x.strokeStyle = "#fff"; x.stroke(); };
    { // basin line: plumes are measured only north of it
      const r = P.LINE.row, w = Math.floor(r) * P.W; let c0 = -1, c1 = 0; for (let c = 0; c < P.W; c++) if (zones[w + c] & 1) { if (c0 < 0) c0 = c; c1 = c + 1; }
      const p = L([c0, r]), e = L([c1, r]); x.setLineDash([6, 5]);
      for (const [col, lw] of [["rgba(0,0,0,.6)", 3.5], ["#fff", 1.8]]) { x.strokeStyle = col; x.lineWidth = lw; x.beginPath(); x.moveTo(...p); x.lineTo(...e); x.stroke(); }
      x.setLineDash([]); halo(P.LINE.label, p[0] - 8, p[1] + 4, 12, "right"); x.textAlign = "left";
    }
    for (const [n, X, Y] of [...Object.values(P.SRC).flatMap(s => s.points), ...P.MARKS]) { const p = L(P.px(X, Y)); dot(p, 4.5, "#111"); x.font = '600 13px "Instrument Sans",system-ui,sans-serif'; halo(n, Math.min(p[0] + 9, b.width - x.measureText(n).width - 4), p[1] + 5); }
    for (const p of plumes(scene.p)) if (p.some && p.cx) { // mouth -> centre arrow
      const a = L(p.ref), z = L([p.cx, p.cy]), an = Math.atan2(z[1] - a[1], z[0] - a[0]);
      for (const [col, lw] of [["#fff", 5], ["#111", 2.5]]) { x.strokeStyle = col; x.lineWidth = lw; x.beginPath(); x.moveTo(...a); x.lineTo(...z); x.stroke(); }
      if (Math.hypot(z[0] - a[0], z[1] - a[1]) > 14) for (const [col, lw] of [["#fff", 5], ["#111", 2.5]]) { x.strokeStyle = col; x.lineWidth = lw; x.beginPath(); for (const q of [2.6, -2.6]) { x.moveTo(...z); x.lineTo(z[0] + 10 * Math.cos(an + q), z[1] + 10 * Math.sin(an + q)); } x.stroke(); }
    }
    // scale bar
    const km = [1, 2, 5, 10, 20].find(v => v * 25 * k > 46) || 20, sw = km * 25 * k, sy = b.height - 18;
    for (const [col, lw] of [[bg, 6], [ink, 2.5]]) { x.strokeStyle = col; x.lineWidth = lw; x.beginPath(); x.moveTo(14, sy); x.lineTo(14 + sw, sy); x.stroke(); }
    halo(km + " km", 14, sy - 8);
    // 24 h mean wind, pointing where it blows to
    const wd = S[cur].wind.lagoon, [wu, wv] = wd.m24, wm = Math.hypot(wu, wv) || 1, wx = 46, wy = b.height * .45, ux = wu / wm, uy = -wv / wm;
    for (const [col, lw] of [[bg, 9], [ink, 4]]) { x.strokeStyle = col; x.lineWidth = lw; x.lineJoin = "round"; x.beginPath(); x.moveTo(wx - 22 * ux, wy - 22 * uy); x.lineTo(wx + 22 * ux, wy + 22 * uy); for (const q of [2.5, -2.5]) { const h = Math.atan2(uy, ux) + q; x.moveTo(wx + 22 * ux, wy + 22 * uy); x.lineTo(wx + 22 * ux + 13 * Math.cos(h), wy + 22 * uy + 13 * Math.sin(h)); } x.stroke(); }
    halo("Wind", wx, wy + 44, 13, "center"); halo(wd.speed24.toFixed(1) + " m/s", wx, wy + 60, 13, "center"); x.textAlign = "left";
    if (hover) { const p = L(hover); for (const [col, lw] of [["#fff", 4], ["#111", 1.5]]) { x.strokeStyle = col; x.lineWidth = lw; x.beginPath(); x.moveTo(p[0] - 9, p[1]); x.lineTo(p[0] + 9, p[1]); x.moveTo(p[0], p[1] - 9); x.lineTo(p[0], p[1] + 9); x.stroke(); } }
  }
}

function readout() {
  const el = $("read"); if (!hover || !scene) return el.textContent = "";
  const c = Math.floor(hover[0]), r = Math.floor(hover[1]);
  if (c < 0 || r < 0 || c >= P.W || r >= P.H) return el.textContent = "";
  const i = r * P.W + c;
  el.textContent = zones[i] & 64 ? "Outside the map" : zones[i] & 16 ? "Land" : scene.t[i] ? `about ${n1(P.FNU[scene.t[i]])} FNU` : "Cloud, shadow, shore or no data";
}

const cell = (tr, t, tag = "td") => { const e = document.createElement(tag); e.textContent = t; tr.append(e); };
const name = k => P.SRC[k].label;
function panel() {
  const s = S[cur], q = scene.p, keys = Object.keys(P.SRC), ps = keys.map(k => q[k]), say = [];
  for (const k of keys) { const n = q[k], nm = P.SRC[k].label, m = P.SRC[k].points.length > 1 ? "mouths" : "mouth";
    if (!n) say.push(`${nm}: too much cloud to outline a plume.`);
    else if (!n.some) say.push(`${nm}: no plume under this rule.`);
    else if (n.leaked) say.push(`${nm}: ${n.type === "clear" ? "clearer" : "turbid"} water fills over half the visible lagoon, so there is no distinct plume.`);
    else say.push(`${nm}: ${n.type === "clear" ? "clearer" : "more turbid"} water over ${n1(n.area)} km², up to ${n1(n.max)} km from the ${m}${n.low ? " (low contrast)" : ""}.`);
  }
  $("say").textContent = say.join("\n");
  $("sub").textContent = `${fmt(s.date)}, ${s.time} UTC. ${Math.round(s.valid * 100)}% of the lagoon visible${s.median != null ? `, typical turbidity about ${n1(s.median)} FNU` : ""}.`;
  const t = document.createElement("table"), row = (l, f) => { const tr = t.insertRow(); cell(tr, l); for (const p of ps) cell(tr, p ? f(p) : "–"); };
  const hd = t.insertRow(); cell(hd, "", "th"); for (const k of keys) cell(hd, P.SRC[k].label, "th");
  const has = f => p => p.some && p.cx ? f(p) : "–";
  row("Type", p => p.some ? p.type === "clear" ? "clearer" : "turbid" : "none");
  row("Area", p => `${p.some ? n1(p.area) : "0"} km²`);
  row("Farthest point", has(p => `${n1(p.max)} km`));
  row("Centre from source", has(p => `${n1(p.dist)} km ${dir(p.bearing)}`));
  row("Long axis", has(p => `${dir(p.axis)}–${dir(p.axis + 180)}`));
  row("Length to width", has(p => p.elong.toFixed(1)));
  row("Edge at", p => `${p.type === "clear" ? "≤" : "≥"} ${p.thr.toFixed(1)} FNU`);
  row("Background", p => ""); keys.forEach((k, i) => t.rows[t.rows.length - 1].cells[i + 1].textContent = q[k] ? s[k].bg.toFixed(1) + " FNU" : "–");
  $("met").replaceChildren(t);
  const w = []; const def = isDefault();
  if (def && s.clip && q.nemunas?.some) w.push("The outline is cut at the dashed line (55.20° N). Similar water continues south of it, but isn’t counted.");
  if (s.seam) w.push("The image is joined from tiles, and a step in turbidity is left at a join inside the lagoon on this date.");
  const low = keys.filter(k => q[k]?.some && q[k].low).map(name);
  if (low.length) w.push(`Low contrast at the ${low.join(" and ")} mouth${low.length > 1 || low[0] === "Nemunas" ? "s" : ""}: the water there does not itself pass the limit, so the outline is uncertain${def ? " and is left out of the main results" : ""}.`);
  if (q.nemunas?.some && Math.abs(q.nemunas.max - 40.1) < .2) w.push("The Nemunas plume reaches the north end of the lagoon, so its farthest distance is limited by the shore.");
  if (!def) w.push("Recalculated here on a coarser grid, so values can differ from the full-resolution results: usually by very little, on a few dates by a lot.");
  $("warn").textContent = w.join(" ");
  windPanel(s);
}

function windPanel(s) {
  const el = $("wind"); el.replaceChildren();
  const add = (pt, title) => {
    const w = s.wind[pt], [u, v] = w.m24, from = (Math.atan2(-u, -v) * 180 / Math.PI + 360) % 360, to = (from + 180) % 360;
    const sp = w.u.map((a, i) => Math.hypot(a, w.v[i])), mx = Math.max(10, ...sp), X = i => 4 + i * 212 / 47, Y = a => 62 - a / mx * 50;
    const arrows = [3, 11, 19, 27, 35, 43].map(i => `<g transform="translate(${X(i)} 78) rotate(${(Math.atan2(w.u[i], w.v[i]) * 180 / Math.PI).toFixed(0)})"><path d="M0 7V-7M-4 -2L0 -7L4 -2" fill="none" stroke="var(--ink)" stroke-width="1.6"/></g>`).join("");
    const d = document.createElement("div"); d.className = "wind"; d.style.marginTop = "10px";
    d.innerHTML = `<svg viewBox="-52 -52 104 104" role="img" aria-label="Wind direction"><circle r="38" fill="var(--fill)" stroke="var(--line)"/>${[["N", 0, -41], ["E", 45, 4], ["S", 0, 51], ["W", -45, 4]].map(a => `<text x="${a[1]}" y="${a[2]}" text-anchor="middle" font-size="12" fill="var(--soft)">${a[0]}</text>`).join("")}<g transform="rotate(${to.toFixed(0)})"><path d="M0 26V-26M-9 -14L0 -26L9 -14" fill="none" stroke="var(--ink)" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/></g></svg>
<div><p>${title}</p><p class="big">${w.speed24.toFixed(1)} m/s</p><p class="sub" style="margin:2px 0 0">from the ${dirWord(from)}, 24 h mean</p></div>`;
    el.append(d);
    const g = document.createElement("div");
    g.innerHTML = `<svg viewBox="0 0 220 108" style="width:100%;display:block" role="img" aria-label="Hourly wind speed over 48 hours, peak ${Math.max(...sp).toFixed(1)} metres per second"><path d="M4 62H216M4 ${Y(5)}H216M4 ${Y(10)}H216" stroke="var(--line)" stroke-width=".7"/><path d="M${sp.map((a, i) => X(i).toFixed(1) + " " + Y(a).toFixed(1)).join("L")}" fill="none" stroke="var(--clear)" stroke-width="2" stroke-linejoin="round"/><text x="4" y="${Y(5) - 2}" font-size="8" fill="var(--soft)" stroke="var(--bg)" stroke-width="3" paint-order="stroke">5 m/s</text><text x="4" y="${Y(10) - 2}" font-size="8" fill="var(--soft)" stroke="var(--bg)" stroke-width="3" paint-order="stroke">10 m/s</text>${arrows}<text x="4" y="102" font-size="8" fill="var(--soft)">48 h before</text><text x="216" y="102" text-anchor="end" font-size="8" fill="var(--soft)">10:00 UTC</text><line id="wl${pt}" y1="8" y2="62" stroke="var(--ink)" stroke-width=".8" visibility="hidden"/></svg><p class="sub" style="margin:0" aria-live="off">6 h mean ${Math.hypot(...w.m6).toFixed(1)} m/s, 12 h mean ${Math.hypot(...w.m12).toFixed(1)} m/s</p>`;
    const sv = g.firstChild, ln = sv.querySelector("line"), cap = g.lastChild, base = cap.textContent;
    sv.onpointermove = e => { const b = sv.getBoundingClientRect(), i = Math.max(0, Math.min(47, Math.round(((e.clientX - b.left) / b.width * 220 - 4) / 212 * 47))); ln.setAttribute("x1", X(i)); ln.setAttribute("x2", X(i)); ln.setAttribute("visibility", "visible"); cap.textContent = `${47 - i ? 47 - i + " h before" : "At 10:00 UTC"}: ${sp[i].toFixed(1)} m/s from the ${dirWord((Math.atan2(-w.u[i], -w.v[i]) * 180 / Math.PI + 360) % 360)}`; };
    sv.onpointerleave = () => { ln.setAttribute("visibility", "hidden"); cap.textContent = base; };
    el.append(g);
  };
  add("lagoon", "Lagoon");
}

function calendar() {
  const el = $("year"), w = el.clientWidth, L = 44, R = 12, yrs = [...new Set(S.map(s => s.date.slice(0, 4)))], rh = 26, H = yrs.length * rh + 24;
  const x = d => L + (days(d.slice(0, 4) + "-03-01", d) + .5) / 275 * (w - L - R), y = d => 14 + yrs.indexOf(d.slice(0, 4)) * rh, NS = "http://www.w3.org/2000/svg";
  el.setAttribute("viewBox", `0 0 ${w} ${H}`); el.style.height = H + "px"; el.replaceChildren();
  const mk = (t, a, txt) => { const e = document.createElementNS(NS, t); for (const k in a) e.setAttribute(k, a[k]); if (txt != null) e.textContent = txt; el.append(e); return e; };
  yrs.forEach((yr, i) => { mk("text", {x: 0, y: 19 + i * rh, "font-size": 13, fill: "var(--soft)"}, yr); mk("line", {x1: L, x2: w - R, y1: 14 + i * rh, y2: 14 + i * rh, stroke: "var(--line)"}); });
  ["Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov"].forEach((m, i) => mk("text", {x: x(`2018-${String(i + 3).padStart(2, 0)}-01`), y: H - 4, "font-size": 13, fill: "var(--soft)"}, m));
  S.forEach((s, i) => {
    const t = s.nemunas.ok ? s.nemunas.mouth >= s.nemunas.bg ? "turbid" : "clear" : "none", on = i === cur;
    if (on) mk("circle", {cx: x(s.date), cy: y(s.date), r: 11, fill: "none", stroke: "var(--hot)", "stroke-width": 3});
    const c = mk("circle", {cx: x(s.date), cy: y(s.date), r: t !== "none" && s.nemunas.low ? 3 : 5.5, fill: t === "none" ? "var(--bg)" : `var(--${t})`, stroke: t === "none" ? "var(--soft)" : "var(--bg)", "stroke-width": t === "none" ? 2 : 1.5});
    const ti = document.createElementNS(NS, "title"); ti.textContent = fmt(s.date); c.append(ti);
  });
  el.onclick = e => { const b = el.getBoundingClientRect(), X = e.clientX - b.left, Y = e.clientY - b.top; let m = -1, best = 24; S.forEach((s, i) => { const d = Math.hypot(x(s.date) - X, y(s.date) - Y); if (d < best) { best = d; m = i; } }); if (m >= 0) go(m); };
}

function recompute() { if (!scene) return; scene.p = infer(scene.t, S[cur], scene.full); scene.ghost = st.ghost && scene.prev ? infer(scene.prev.t, S[cur - 1], scene.prev.full) : null; panel(); draw(); }

async function go(i, note = "") {
  const my = ++token; cur = i; st.date = S[i].date;
  $("day").value = st.date; $("note").textContent = note; $("prev").disabled = i === 0; $("next").disabled = i === S.length - 1;
  try { if (location.hash.slice(1) !== st.date) history.replaceState(null, "", "#" + st.date); } catch {}
  calendar(); $("load").textContent = "Loading " + fmt(st.date) + "…";
  try {
    const [a, b] = await Promise.all([load(i), st.ghost && i ? load(i - 1) : null]);
    if (my !== token) return;
    scene = {...a, prev: b}; paint(); recompute(); readout(); $("load").textContent = "";
    for (const j of [i + 1, i - 1]) if (S[j]) load(j).catch(() => {});
  } catch (e) { if (my === token) $("load").textContent = "Could not load this image. Try again."; }
}

function goDate(d) {
  if (!S.length || !zones) return; // still starting; start() reads the date from the address
  const i = S.findIndex(s => s.date === d); if (i >= 0) return go(i);
  let b = 0; S.forEach((s, j) => { if (Object.keys(P.SRC).some(k => s[k]?.ok) && Math.abs(days(s.date, d)) < Math.abs(days(S[b].date, d))) b = j; });
  const g = days(d, S[b].date), m = +d.slice(5, 7), c = PASS.get(d), first = S[0].date, last = S.at(-1).date;
  const why = d > last ? `The archive ends on ${fmt(last)}.` : d < first ? `The archive starts on ${fmt(first)}.` : m < 3 || m > 11 ? "Winter images (December to February) are not processed because of ice." : c == null ? "No full Sentinel-2 pass over the lagoon that day." : `The satellite passed, but cloud hid too much (${c}% of the tile cloudy).`;
  go(b, `${fmt(d)}: ${why} Showing the nearest usable image, ${fmt(S[b].date)}, ${plural(Math.abs(g))} ${g > 0 ? "later" : "earlier"}.`);
}

function sync() {
  $("fc").value = st.fc; $("ft").value = st.ft; $("ghost").checked = st.ghost;
  $("ofc").textContent = `÷ ${st.fc.toFixed(2)}`; $("oft").textContent = `× ${st.ft.toFixed(2)}`;
  for (const [id, k] of [["kind", "kind"], ["view", "view"]]) for (const b of $(id).children) b.setAttribute("aria-pressed", b.dataset.v === st[k]);
  $("mc").hidden = st.view === "turb"; $("mt").hidden = st.view === "colour";
  $("mc").style.display = st.view === "turb" ? "none" : ""; $("mt").style.display = st.view === "colour" ? "none" : "";
}

// controls
$("prev").onclick = () => cur > 0 && go(cur - 1); $("next").onclick = () => cur < S.length - 1 && go(cur + 1);
$("day").onchange = e => { if (/^\d{4}-\d\d-\d\d$/.test(e.target.value)) goDate(e.target.value); };
addEventListener("keydown", e => { if (e.target.matches("input")) return; if (e.key === "ArrowLeft") $("prev").click(); if (e.key === "ArrowRight") $("next").click(); });
let wait; const later = () => { clearTimeout(wait); wait = setTimeout(recompute, 60); };
for (const k of ["fc", "ft"]) $(k).oninput = e => { st[k] = +e.target.value; sync(); later(); };
$("kind").onclick = e => { if (e.target.dataset.v) { st.kind = e.target.dataset.v; sync(); recompute(); } };
$("view").onclick = e => { if (e.target.dataset.v) { st.view = e.target.dataset.v; sync(); view.auto = true; draw(); } };
$("ghost").onchange = e => { st.ghost = e.target.checked; go(cur, $("note").textContent); };
$("reset").onclick = () => { Object.assign(st, {fc: P.RULE.clear, ft: P.RULE.turbid, kind: "auto"}); sync(); recompute(); };
const zoomAt = (f, X, Y) => { view.x = X - (X - view.x) * f; view.y = Y - (Y - view.y) * f; view.k *= f; clampView(); draw(); };
$("zoom").onclick = e => { const z = e.target.dataset.z; if (z == null) return; if (+z) { const b = box(); zoomAt(+z, b.width / 2, b.height / 2); } else { fit(); draw(); } };
for (const c of Object.values(cv)) {
  const pts = new Map(), at = e => { const b = c.getBoundingClientRect(); return [e.clientX - b.left, e.clientY - b.top]; };
  c.addEventListener("wheel", e => { e.preventDefault(); zoomAt(Math.exp(-e.deltaY * .0015), ...at(e)); }, {passive: false});
  c.onpointerdown = e => { c.setPointerCapture(e.pointerId); pts.set(e.pointerId, at(e)); };
  c.onpointerup = c.onpointercancel = e => pts.delete(e.pointerId);
  c.onpointerleave = () => { hover = null; readout(); draw(); };
  c.onpointermove = e => {
    const p = at(e), o = pts.get(e.pointerId);
    if (o) {
      const oth = [...pts].find(([id]) => id !== e.pointerId)?.[1];
      if (oth) zoomAt(Math.hypot(p[0] - oth[0], p[1] - oth[1]) / Math.max(1, Math.hypot(o[0] - oth[0], o[1] - oth[1])), (p[0] + oth[0]) / 2, (p[1] + oth[1]) / 2);
      else { view.x += p[0] - o[0]; view.y += p[1] - o[1]; clampView(); }
      pts.set(e.pointerId, p);
    }
    hover = [(p[0] - view.x) / view.k, (p[1] - view.y) / view.k]; readout(); draw();
  };
}
const ro = new ResizeObserver(() => { if (view.auto) fit(); else clampView(); draw(); }); ro.observe($("maps"));
const rc = new ResizeObserver(() => S.length && calendar()); rc.observe($("year").parentElement);
const theme = () => { if (scene) { paint(); draw(); } };
new MutationObserver(theme).observe(root, {attributes: true, attributeFilter: ["data-theme"]});
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", theme);
addEventListener("hashchange", () => { const h = location.hash.slice(1); if (/^\d{4}-\d\d-\d\d$/.test(h) && h !== st.date) goDate(h); });

$("ramp").style.background = `linear-gradient(90deg,${RAMP.map(c => `rgb(${c})`).join(",")})`;
$("ticks").innerHTML = [2, 5, 10, 20, 40].map(v => `<span style="left:${pos(v) * 100}%">${v}</span>`).join("");
$("key").innerHTML = `<span><i style="background:var(--clear)"></i>Nemunas water clearer than the lagoon</span><span><i style="background:var(--turbid)"></i>Nemunas water more turbid</span><span><i style="width:6px;height:6px;background:var(--clear);vertical-align:1px"></i>Small dot: low contrast</span><span><i style="border:2px solid var(--soft)"></i>Too much cloud for the Nemunas</span>`;

async function start() {
  try {
    const [g, a, b, z] = await Promise.all([get("data/grid.json").then(r => r.json()), get("data/scenes.json").then(r => r.json()), get("data/passes.json").then(r => r.json()), get("data/zones.png").then(r => r.blob())]);
    P.setup(g); Object.assign(st, {fc: P.RULE.clear, ft: P.RULE.turbid}); sync(); S = a; zones = await bytes(z); for (const p of b) PASS.set(p.date, p.cloud);
    const t = new Date(); $("day").max = `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, 0)}-${String(t.getDate()).padStart(2, 0)}`;
    const h = location.hash.slice(1); goDate(/^\d{4}-\d\d-\d\d$/.test(h) ? h : st.date);
  } catch (e) { $("load").textContent = "Could not load the scene list. Reload the page."; }
}
start();
}
