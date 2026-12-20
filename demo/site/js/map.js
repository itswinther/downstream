/* Downstream demo: drawing the city and painting one moment of a desk's replay.
   Colours come from the 10-minute frames; who is drinking it, who is warned and the counts come
   from the hourly values the build computed exactly (never re-derived here). */
(() => {
  "use strict";
  const NS = "http://www.w3.org/2000/svg", PER = 6, HOURS = 48;
  const LOG0 = Math.log10(0.05), LOG1 = Math.log10(5);
  const RAMP = [[205, 190, 241], [154, 127, 224], [90, 50, 195], [42, 17, 110]];   // 0.05 .. 5 mg/L, log scale
  const WATER = "#7FB3DD";
  const HOME_CLEAN = "--hw:#FFFFFF;--hr:#8F9DA9;--hn:#BFCCD7;--hs:#6F7E8A";
  const HOME_OFF = "--hw:#D9DFE4;--hr:#AEB7BF;--hn:#C4CCD3;--hs:#98A3AD";
  const U = 0.95;
  let uid = 0;

  function el(tag, attrs = {}, parent) {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }
  const P = (x, y) => [x, 40 - y];
  const shade = (rgb, f) => rgb.map(v => Math.round(v * f));
  const rgbs = a => `rgb(${a.join(",")})`;
  function concRGB(c) {
    if (!(c >= 0.05)) return null;
    let t = (Math.log10(Math.min(c, 5)) - LOG0) / (LOG1 - LOG0);
    t = Math.max(0, Math.min(1, t)) * 3;
    const i = Math.min(2, Math.floor(t)), f = t - i;
    return RAMP[i].map((x, k) => Math.round(x + (RAMP[i + 1][k] - x) * f));
  }
  const homeStyle = c => c ? `--hw:${rgbs(c)};--hr:${rgbs(shade(c, .62))};--hn:${rgbs(shade(c, .78))};--hs:${rgbs(shade(c, .5))}` : HOME_CLEAN;

  // homes: a house per few hundred people; an apartment block where a junction serves 1,600 or more
  function layout(pop) {
    if (pop < 300) return { r: 0.62 * U, items: [["h", 0, 0.45 * U, U]] };
    if (pop < 900) return { r: 0.98 * U, items: [["h", -0.5 * U, 0.42 * U, U * 0.92], ["h", 0.52 * U, 0.55 * U, U * 0.92]] };
    if (pop < 1600) return { r: 1.05 * U, items: [["h", 0, -0.05 * U, U * 0.85], ["h", -0.58 * U, 0.62 * U, U * 0.9], ["h", 0.58 * U, 0.62 * U, U * 0.9]] };
    if (pop < 2500) return { r: 1.05 * U, items: [["a", 0.32 * U, 0.62 * U, U * 0.95], ["h", -0.55 * U, 0.62 * U, U * 0.85]] };
    return { r: 1.25 * U, items: [["a", 0, 0.55 * U, U], ["h", -0.95 * U, 0.68 * U, U * 0.8], ["h", 0.95 * U, 0.68 * U, U * 0.8]] };
  }
  const homeR = n => n.pop ? layout(n.pop).r : 0.2;
  function drawHouse(g, x, y, s) {   // x, y: bottom centre
    el("rect", { x: x + 0.2 * s, y: y - 0.95 * s, width: 0.13 * s, height: 0.32 * s, class: "hr" }, g);
    el("rect", { x: x - 0.42 * s, y: y - 0.56 * s, width: 0.84 * s, height: 0.56 * s, class: "hw" }, g);
    el("path", { d: `M${x - 0.58 * s} ${y - 0.5 * s} L${x} ${y - 1.02 * s} L${x + 0.58 * s} ${y - 0.5 * s} Z`, class: "hr" }, g);
    el("rect", { x: x - 0.08 * s, y: y - 0.3 * s, width: 0.16 * s, height: 0.3 * s, class: "hn" }, g);
    el("rect", { x: x - 0.33 * s, y: y - 0.43 * s, width: 0.15 * s, height: 0.13 * s, class: "hn" }, g);
    el("rect", { x: x + 0.18 * s, y: y - 0.43 * s, width: 0.15 * s, height: 0.13 * s, class: "hn" }, g);
  }
  function drawApt(g, x, y, s) {
    const w = 0.9 * s, ht = 1.4 * s;
    el("rect", { x: x - w / 2, y: y - ht, width: w, height: ht, class: "hw" }, g);
    el("rect", { x: x - w / 2 - 0.05 * s, y: y - ht - 0.1 * s, width: w + 0.1 * s, height: 0.12 * s, class: "hr" }, g);
    for (let r = 0; r < 4; r++) for (let c = 0; c < 3; c++)
      el("rect", { x: x - w / 2 + 0.12 * s + c * 0.25 * s, y: y - ht + 0.14 * s + r * 0.27 * s, width: 0.15 * s, height: 0.14 * s, class: "hn" }, g);
    el("rect", { x: x - 0.09 * s, y: y - 0.22 * s, width: 0.18 * s, height: 0.22 * s, class: "hr" }, g);
  }
  function homeIcon(style, extra = "") {
    const svg = el("svg", { width: 22, height: 20, viewBox: "-11 -11 22 20", "aria-hidden": "true" });
    svg.innerHTML = extra;
    drawHouse(el("g", { style }, svg), 0, 5.5, 12);
    return svg.outerHTML;
  }

  /** Concentrations from the shipped bytes: 0 below 0.01 mg/L, else log10 over [0.01, 10]. */
  function decodeFrames(desk) {
    if (desk._fr || desk.status !== "ok") return;
    desk._fr = {};
    for (const [j, s] of Object.entries(desk.frames)) {
      const bin = atob(s), a = new Float32Array(bin.length);
      for (let i = 0; i < bin.length; i++) { const b = bin.charCodeAt(i); a[i] = b ? 10 ** (-2 + (b - 1) * 3 / 254) : 0; }
      desk._fr[j] = a;
    }
  }
  function conc(desk, j, t) {
    const fr = desk._fr && desk._fr[j];
    if (!fr) return 0;
    const f = t * PER, i = Math.min(Math.floor(f), fr.length - 1), k = Math.min(i + 1, fr.length - 1);
    return fr[i] + (fr[k] - fr[i]) * (f - i);
  }
  const hourOf = t => Math.max(0, Math.min(HOURS - 1, Math.floor(t)));

  function buildMap(svg, geo, desk, opts) {
    const id = ++uid, N = geo.nodes, sc = opts.scenario, tip = opts.tip;
    svg.setAttribute("preserveAspectRatio", "xMidYMid meet");
    const defs = el("defs", {}, svg);
    const gw = el("g", {}, svg), gp = el("g", {}, svg), gf = el("g", {}, svg), gh = el("g", {}, svg),
      gn = el("g", {}, svg), go = el("g", {}, svg), gt = el("g", {}, svg);
    const R = { svg, pipes: [], houses: {}, halos: {}, soft: {}, rings: {}, flush: {}, valves: {}, desk, sc, t: 0 };

    // water bodies: a winding river along the top and a lake to the west (outlines illustrative)
    const river = N.River, lake = N.Lake;
    const lg = el("linearGradient", { id: `rf${id}`, x1: 0, y1: 0, x2: 0, y2: 1 }, defs);
    [["0", "#D3E7F7"], [".5", "#B3D4EF"], ["1", "#D3E7F7"]].forEach(([o, c]) => el("stop", { offset: o, "stop-color": c }, lg));
    const cyR = x => 33.25 + 1.05 * Math.sin(x / 4.4 + 0.2) + 0.3 * Math.sin(x / 1.9 + 1.3);
    const wR = x => 1.55 + 0.45 * Math.sin(x / 5.2 + 1);
    const xs = []; for (let x = -30; x <= 80.01; x += 0.4) xs.push(x);
    const line = pts => pts.map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(2)} ${p[1].toFixed(2)}`).join(" ");
    const band = (a, b) => line(a) + " " + line([...b].reverse()).replace(/^M/, "L") + " Z";
    el("line", { x1: river.x, y1: P(river.x, river.y)[1], x2: river.x, y2: P(river.x, cyR(river.x) - wR(river.x) / 2)[1] + 0.1, stroke: WATER, "stroke-width": "3", "vector-effect": "non-scaling-stroke" }, gw);
    el("path", { d: band(xs.map(x => P(x, cyR(x) + wR(x) / 2 + 0.55 + 0.25 * Math.sin(x * 1.7))), xs.map(x => P(x, cyR(x) - wR(x) / 2 - 0.45 - 0.2 * Math.sin(x * 2.3 + 1)))), class: "bank" }, gw);
    el("path", { d: band(xs.map(x => P(x, cyR(x) + wR(x) / 2)), xs.map(x => P(x, cyR(x) - wR(x) / 2))), class: "river", fill: `url(#rf${id})` }, gw);
    [6, 10.5, 15, 19.5, 30, 34.5, 39, 43.5, 47].forEach((x, i) => {
      const o = i % 2 ? 0.28 : -0.28, a = P(x - 0.8, cyR(x - 0.8) + o), m = P(x, cyR(x) + o + 0.08), b = P(x + 0.8, cyR(x + 0.8) + o);
      el("path", { d: `M${a[0]} ${a[1]} Q${m[0]} ${m[1]} ${b[0]} ${b[1]}`, class: "ripple" }, gw);
    });
    el("path", { id: `rc${id}`, d: line(xs.map(x => P(x, cyR(x) - 0.28))), fill: "none" }, defs);
    el("textPath", { href: `#rc${id}`, startOffset: "64%" }, el("text", { "font-size": "0.95", class: "wlabel" }, gw)).textContent = "River";
    const catmull = p => {
      const n = p.length; let s = `M${p[0][0].toFixed(2)} ${p[0][1].toFixed(2)}`;
      for (let i = 0; i < n; i++) {
        const p0 = p[(i - 1 + n) % n], p1 = p[i], p2 = p[(i + 1) % n], p3 = p[(i + 2) % n];
        s += ` C${(p1[0] + (p2[0] - p0[0]) / 6).toFixed(2)} ${(p1[1] + (p2[1] - p0[1]) / 6).toFixed(2)} ${(p2[0] - (p3[0] - p1[0]) / 6).toFixed(2)} ${(p2[1] - (p3[1] - p1[1]) / 6).toFixed(2)} ${p2[0].toFixed(2)} ${p2[1].toFixed(2)}`;
      }
      return s + " Z";
    };
    const lc = [lake.x - 3.1, lake.y + 0.5], pert = [1, .86, 1.08, .94, 1.06, .9, 1.12, .93, 1.02, .97];
    const blob = (sx, sy, dx = 0, dy = 0) => catmull(pert.map((k, i) => { const a = i / pert.length * 2 * Math.PI; return P(lc[0] + dx + Math.cos(a) * sx * k, lc[1] + dy + Math.sin(a) * sy * k); }));
    el("path", { d: blob(3.75, 2.65), class: "bank lakebank" }, gw);
    el("path", { d: blob(3.1, 2.1), class: "shallows" }, gw);
    el("path", { d: blob(2.0, 1.25, -0.25, 0.1), class: "deep" }, gw);
    el("text", { x: P(...lc)[0] - 0.2, y: P(...lc)[1] + 0.32, "font-size": "0.95", class: "wlabel", "text-anchor": "middle" }, gw).textContent = "Lake";

    const hover = (target, html) => {
      target.addEventListener("mousemove", e => tip.show(e, typeof html === "function" ? html() : html));
      target.addEventListener("mouseleave", tip.hide);
    };
    for (const l of geo.links) {
      const a = N[l.a], b = N[l.b];
      const pts = [[a.x, a.y], ...l.v, [b.x, b.y]].map(q => P(...q));
      const fwd = pts.map(p => p.join(",")).join(" "), back = [...pts].reverse().map(p => p.join(",")).join(" ");
      const w = l.d ? Math.min(6.5, 1.2 + l.d / 10) : 2.4;
      const e = el("polyline", { points: fwd, class: "pipe", stroke: WATER, "stroke-width": w }, gp);
      const f = el("polyline", { points: fwd, class: "flow" }, gf);
      f.style.display = "none";
      R.pipes.push({ l, w, e, f, fwd, back, dir: 0 });
      if (l.kind === "pump") {
        const mx = (pts[0][0] + pts.at(-1)[0]) / 2, my = (pts[0][1] + pts.at(-1)[1]) / 2;
        el("circle", { cx: mx, cy: my, r: 0.55, class: "pump" }, go);
        el("path", { d: `M${mx - 0.22} ${my - 0.3} L${mx + 0.32} ${my} L${mx - 0.22} ${my + 0.3} Z`, fill: "var(--waterdeep)" }, go);
        hover(el("circle", { cx: mx, cy: my, r: 0.9, class: "hit" }, gt), "<b>Pump station</b><br>Pushes water into the mains");
      }
    }
    for (const [nid, n] of Object.entries(N)) {
      const [x, y] = P(n.x, n.y);
      if (n.kind === "tank") {
        const g = el("g", {}, go), leg = { stroke: "var(--waterdeep)", "stroke-width": "1.3", "vector-effect": "non-scaling-stroke" };
        el("line", { x1: x - 0.35, y1: y + 0.1, x2: x - 0.5, y2: y + 0.9, ...leg }, g);
        el("line", { x1: x + 0.35, y1: y + 0.1, x2: x + 0.5, y2: y + 0.9, ...leg }, g);
        el("rect", { x: x - 0.6, y: y - 0.75, width: 1.2, height: 0.9, rx: 0.25, class: "tower" }, g);
        if (opts.callouts) {
          R.towerLabels = R.towerLabels || el("g", { class: "call" }, gt);
          el("text", { x: x + 0.9, y: y + 0.1, "font-size": "0.8", class: "lm" }, R.towerLabels).textContent = "Water tower";
        }
        hover(el("circle", { cx: x, cy: y, r: 1, class: "hit" }, gt), "<b>Water tower</b><br>Stores water and evens out the flow");
        continue;
      }
      if (n.kind === "reservoir") { el("circle", { cx: x, cy: y, r: 0.35, fill: "var(--waterdeep)" }, go); continue; }
      el("circle", { cx: x, cy: y, r: 0.16, class: "joint" }, gn);
      if (!n.pop) continue;
      const L = layout(n.pop), s = L.r;
      R.soft[nid] = el("circle", { cx: x, cy: y, r: s + 0.55, class: "halo-soft", visibility: "hidden" }, gh);
      const home = el("g", { class: "home", style: HOME_CLEAN }, gn);
      for (const [kind, dx, dy, sz] of [...L.items].sort((p, q) => p[2] - q[2])) (kind === "a" ? drawApt : drawHouse)(home, x + dx, y + dy, sz);
      R.houses[nid] = home;
      R.halos[nid] = el("circle", { cx: x, cy: y, r: s + 0.3, class: "halo", visibility: "hidden" }, gn);
      R.rings[nid] = [el("circle", { cx: x, cy: y, r: s + 0.2, class: "ring-under", visibility: "hidden" }, gn),
        el("circle", { cx: x, cy: y, r: s + 0.2, class: "ring", visibility: "hidden" }, gn)];
      hover(el("circle", { cx: x, cy: y, r: s + 0.35, class: "hit" }, gt), () => homeTip(R, nid, geo));
    }
    for (const sId of geo.sensors) {
      const n = N[sId], [x, y] = P(n.x, n.y), r = homeR(n) + 0.22;
      el("rect", { x: x - r, y: y - r, width: 2 * r, height: 2 * r, rx: 0.15, class: "sensor" }, go);
    }
    {
      const n = N[sc.source], [x, y] = P(n.x, n.y), r = 0.75;
      R.src = el("g", { visibility: "hidden" }, gt);
      el("path", { d: `M${x + 1.1} ${y - r} l${r} ${r} l${-r} ${r} l${-r} ${-r} Z`, class: "src" }, R.src);
      el("line", { x1: x + 0.35, y1: y, x2: x + 1.1 - r, y2: y, stroke: "var(--ink)", "stroke-width": "1", "vector-effect": "non-scaling-stroke" }, R.src);
      el("text", { x: x + 2.15, y: y + 0.3, "font-size": "0.85", class: "srclab" }, R.src).textContent = "Injected here (hidden from both desks)";
    }
    // fit the city and the lake, measured before any desk's own marks or the opening labels, so
    // every map of a scenario shares one scale; the river runs out of frame on both sides
    {
      const parent = svg.parentNode, next = svg.nextSibling;   // measure off-screen, then put it back
      svg.style.position = "absolute"; svg.style.visibility = "hidden";
      document.body.appendChild(svg);
      const boxes = [gp, gn, go, R.src, ...gw.querySelectorAll(".lakebank")].map(g => g.getBBox()).filter(b => b.width);
      svg.remove(); svg.style.position = ""; svg.style.visibility = "";
      if (parent) parent.insertBefore(svg, next);
      const x0 = Math.min(...boxes.map(b => b.x)), x1 = Math.max(...boxes.map(b => b.x + b.width));
      const y0 = P(0, cyR(river.x) + wR(river.x) / 2 + 1.0)[1], y1 = Math.max(...boxes.map(b => b.y + b.height));
      const m = 0.8;
      svg.setAttribute("viewBox", `${x0 - m} ${y0} ${x1 - x0 + 2 * m} ${y1 - y0 + m}`);
    }
    if (desk.status === "ok") {
      for (const [node] of desk.flushes) {
        if (R.flush[node]) continue;
        const n = N[node], [x, y] = P(n.x, n.y);
        const g = el("g", { visibility: "hidden", stroke: "var(--flush)", "stroke-width": "1.4", "stroke-linecap": "round" }, go);
        for (const a of [-40, 0, 40]) {
          const r0 = homeR(n) + 0.2, r1 = r0 + 0.8, rad = a * Math.PI / 180;
          el("line", { x1: x + r0 * Math.cos(rad), y1: y - r0 * Math.sin(rad), x2: x + r1 * Math.cos(rad), y2: y - r1 * Math.sin(rad), "vector-effect": "non-scaling-stroke" }, g);
        }
        R.flush[node] = g;
      }
      for (const [pipe] of desk.closed) {
        const l = geo.links.find(k => k.id === pipe); if (!l || R.valves[pipe]) continue;
        const a = P(N[l.a].x, N[l.a].y), b = P(N[l.b].x, N[l.b].y), cx = (a[0] + b[0]) / 2, cy = (a[1] + b[1]) / 2, s = 0.5;
        R.valves[pipe] = el("path", { d: `M${cx - s} ${cy - s * 0.7} L${cx + s} ${cy + s * 0.7} L${cx + s} ${cy - s * 0.7} L${cx - s} ${cy + s * 0.7} Z`, fill: "var(--valve)", visibility: "hidden" }, go);
      }
    }
    if (opts.callouts) {
      R.call = el("g", { class: "call" }, gt);
      const call = (node, lx, ly, lines) => {
        const n = N[node], [x, y] = P(n.x, n.y), [tx, ty] = P(lx, ly);
        el("circle", { cx: x, cy: y, r: homeR(n) + 0.5 }, R.call);
        el("line", { x1: x, y1: y, x2: tx, y2: ty - 0.4 }, R.call);
        lines.forEach((s, i) => { el("text", { x: tx, y: ty + i * 1.05, "font-size": "0.9" }, R.call).textContent = s; });
      };
      call("Lake", 9.5, 23.6, ["Water comes in from", "a river and a lake"]);
      call("109", 8.5, 14.5, ["Homes: a bigger house", "means more people"]);
      call("35", 33.5, 12.6, ["Sensors test the water", "every hour"]);
      call("119", 31.5, 27.4, ["Pipes carry it to homes;", "the dashes show the flow"]);
    }
    decodeFrames(desk);
    return R;
  }

  function homeTip(R, nid, geo) {
    const d = R.desk, n = geo.nodes[nid], t = R.t, hh = hourOf(t);
    const lines = [`<b>${n.pop.toLocaleString("en-US")} people</b> (junction ${nid})`];
    if (geo.sensors.includes(nid)) lines.push("A sensor is here");
    if (d.status !== "ok") return lines.join("<br>");
    const c = conc(d, nid, t);
    lines.splice(1, 0, c >= 0.05 ? `${c.toFixed(2)} mg/L in their water` : "Their water is clean");
    if ((d.outages[nid] || []).includes(hh)) lines.push("Cut off: no water");
    else if (d.notices[nid] != null && hh >= d.notices[nid]) lines.push(`Warned at hour ${d.notices[nid]}: not drinking it`);
    else if (d.hot[nid] && d.hot[nid][hh] === "1") lines.push(`<span style="color:#ff9b94">Drinking it, no warning</span>`);
    return lines.join("<br>");
  }

  function set(node, k, v) { if (node["_" + k] !== v) { node.setAttribute(k, v); node["_" + k] = v; } }

  /** Paint the desk at time t (hours, float). Returns the hour's counts from the build, or null. */
  function paintMap(R, t) {
    const d = R.desk, sc = R.sc, hh = hourOf(t);
    R.t = t;
    set(R.src, "visibility", t >= sc.start ? "visible" : "hidden");
    const intro = t < sc.start - 0.15 ? "1" : "0";
    if (R.call) R.call.style.opacity = intro;
    if (R.towerLabels) R.towerLabels.style.opacity = intro;
    if (d.status !== "ok") return null;
    for (const p of R.pipes) {
      const col = concRGB((conc(d, p.l.a, t) + conc(d, p.l.b, t)) / 2);
      set(p.e, "stroke", col ? rgbs(col) : WATER);
      set(p.e, "stroke-width", col ? p.w + 1.2 : p.w);
      const code = (d.flows[p.l.id] || "")[hh] || "0", dir = code === "0" ? 0 : code === code.toLowerCase() ? 1 : -1;
      if (dir !== p.dir) {
        p.dir = dir;
        p.f.setAttribute("points", dir < 0 ? p.back : p.fwd);
        p.f.style.display = dir ? "" : "none";
      }
      const speed = { a: "slow", b: "", c: "fast" }[code.toLowerCase()] || "";
      set(p.f, "class", `flow ${speed} ${col ? "dirty" : ""}`.trim());
    }
    for (const [nid, home] of Object.entries(R.houses)) {
      const off = (d.outages[nid] || []).includes(hh);
      const noticed = d.notices[nid] != null && hh >= d.notices[nid];
      const hot = !!(d.hot[nid] && d.hot[nid][hh] === "1");
      set(home, "style", off ? HOME_OFF : homeStyle(concRGB(conc(d, nid, t))));
      set(R.halos[nid], "visibility", hot ? "visible" : "hidden");
      set(R.soft[nid], "visibility", hot ? "visible" : "hidden");
      for (const r of R.rings[nid]) set(r, "visibility", noticed ? "visible" : "hidden");
    }
    for (const [node, g] of Object.entries(R.flush))
      set(g, "visibility", d.flushes.some(([j, h0, n]) => j === node && h0 <= hh && hh < h0 + n) ? "visible" : "hidden");
    for (const [pipe, v] of Object.entries(R.valves)) {
      const on = d.closed.some(([p, a, b]) => p === pipe && a <= hh && (b == null || hh < b));
      set(v, "visibility", on ? "visible" : "hidden");
      R.pipes.find(p => p.l.id === pipe).e.classList.toggle("shut", on);
    }
    return { drinking: d.drinking[hh], warned: d.warned[hh] };
  }

  window.DSMap = { buildMap, paintMap, homeIcon, homeStyle, HOME_CLEAN, HOME_OFF, hourOf };
})();
