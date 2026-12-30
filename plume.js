/* Plume rule on a 40 m grid. Works on the smoothed turbidity image: one byte per pixel, 0 = no data. */
const Plume = (() => {
  // grid and sources come from grid.json, see setup()
  let W, H, N, CELL, X0, Y0, SRC;
  // byte -> FNU: 1-200 are 0.1-20.0 FNU in the maps' own 0.1 steps, 201-255 are 20-150 FNU in log steps
  const FNU = Float64Array.from({length: 256}, (_, b) => !b ? NaN : b <= 200 ? b / 10 : 20 * 7.5 ** ((b - 200) / 55));
  // zones.png bits: 1 lagoon, 32 lagoon north of 55.20 N, 4 discs around the river mouths, 16 land, 64 outside the map
  function setup(g) { ({W, H, CELL, X0, Y0, SRC} = g); api.RULE = g.RULE; api.MARKS = g.MARKS || []; api.LINE = g.LINE; N = W * H; Object.assign(api, {W, H, N, CELL, X0, Y0, SRC}); }
  const px = (x, y) => [(x - X0) / CELL, (Y0 - y) / CELL];

  // threshold in FNU, given the background, the factor and the plume type
  function threshold(bg, factor, type) {
    return type === "clear" ? bg / factor : factor * bg;
  }

  // connected water beyond the threshold that touches the source disc
  function mask(t, zones, source, thr, type) {
    const s = SRC[source], ok = new Uint8Array(256), out = new Uint8Array(N), stack = new Int32Array(N);
    for (let b = 1; b < 256; b++) ok[b] = type === "clear" ? FNU[b] <= thr : FNU[b] >= thr;
    const hot = i => ok[t[i]] && (zones[i] & s.domain);
    let n = 0, dom = 0;
    for (let i = 0; i < N; i++) {
      if (t[i] && (zones[i] & s.full)) dom++; // the leak share is against the source's whole basin
      if ((zones[i] & s.seed) && hot(i)) { out[i] = 1; stack[n++] = i; }
    }
    while (n) {
      const i = stack[--n], c = i % W, r = (i - c) / W;
      for (let y = r - 1; y <= r + 1; y++) for (let x = c - 1; x <= c + 1; x++) {
        if (x < 0 || y < 0 || x >= W || y >= H) continue;
        const j = y * W + x;
        if (!out[j] && hot(j)) { out[j] = 1; stack[n++] = j; }
      }
    }
    return {m: out, dom};
  }

  function metrics({m, dom}, source) {
    const s = SRC[source]; let n = 0, sx = 0, sy = 0, xx = 0, yy = 0, xy = 0, far = -1, fi = 0;
    const pts = s.points.map(p => px(p[1], p[2]));
    for (let i = 0; i < N; i++) if (m[i]) {
      const c = i % W, x = c + .5, y = (i - c) / W + .5;
      n++; sx += x; sy += y; xx += x * x; yy += y * y; xy += x * y;
      let d = Infinity; for (const p of pts) d = Math.min(d, (x - p[0]) ** 2 + (y - p[1]) ** 2);
      if (d > far) { far = d; fi = i; }
    }
    const area = n * CELL * CELL / 1e6;
    if (n < 7) return {area, n};
    const cx = sx / n, cy = sy / n, a = xx / n - cx * cx, d = yy / n - cy * cy, b = -(xy / n - cx * cy); // y up
    const h = Math.hypot((a - d) / 2, b), l1 = (a + d) / 2 + h, l2 = Math.max((a + d) / 2 - h, 1e-9);
    const math = Math.atan2(2 * b, a - d) / 2; // angle of the long axis from east
    const r = px(...s.ref), dx = (cx - r[0]) * CELL / 1000, dy = (r[1] - cy) * CELL / 1000;
    const fx = fi % W + .5, fy = (fi - fi % W) / W + .5;
    const near = pts.reduce((q, p) => Math.hypot(p[0] - fx, p[1] - fy) < Math.hypot(q[0] - fx, q[1] - fy) ? p : q);
    return {area, n, cx, cy, ref: r, far: [fx, fy], farFrom: near, sd1: Math.sqrt(l1),
      dist: Math.hypot(dx, dy), bearing: (Math.atan2(dx, dy) * 180 / Math.PI + 360) % 360,
      axis: ((90 - math * 180 / Math.PI) % 180 + 180) % 180, elong: Math.sqrt(l1 / l2),
      max: Math.sqrt(far) * CELL / 1000, frac: n / Math.max(dom, 1), leaked: n / Math.max(dom, 1) > .5};
  }

  // for drawing only: fill holes and drop specks under 0.05 km2
  function clean(m) {
    const lab = new Uint8Array(N), out = Uint8Array.from(m), q = new Int32Array(N);
    for (let i = 0; i < N; i++) if (!lab[i]) {
      let a = 0, b = 1; q[0] = i; lab[i] = 1; const v = m[i];
      while (a < b) {
        const p = q[a++], c = p % W;
        for (const j of [c ? p - 1 : -1, c < W - 1 ? p + 1 : -1, p - W, p + W])
          if (j >= 0 && j < N && !lab[j] && m[j] === v) { lab[j] = 1; q[b++] = j; }
      }
      if (b < 31) for (let k = 0; k < b; k++) out[q[k]] = 1 - v;
    }
    return out;
  }

  // pixel-edge outline as flat [x1,y1,x2,y2,...] runs
  function edges(m) {
    const e = [], at = (x, y) => x >= 0 && y >= 0 && x < W && y < H ? m[y * W + x] : 0;
    for (let y = 0; y <= H; y++) for (let x = 0, s = -1; x <= W; x++) {
      const on = x < W && at(x, y) !== at(x, y - 1);
      if (on && s < 0) s = x; else if (!on && s >= 0) { e.push(s, y, x, y); s = -1; }
    }
    for (let x = 0; x <= W; x++) for (let y = 0, s = -1; y <= H; y++) {
      const on = y < H && at(x, y) !== at(x - 1, y);
      if (on && s < 0) s = y; else if (!on && s >= 0) { e.push(x, s, x, y); s = -1; }
    }
    return e;
  }
  const api = {setup, FNU, px, threshold, mask, metrics, clean, edges};
  return api;
})();
if (typeof module !== "undefined") module.exports = Plume;
