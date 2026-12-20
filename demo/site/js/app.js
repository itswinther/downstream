/* Downstream demo: scenario loading, playback, captions, timeline, score grid.
   Text that comes from the runs (model summaries, action lines) is escaped before display. */
(() => {
  "use strict";
  const IDX = window.DS_INDEX, M = window.DSMap, H = 48;
  const $ = id => document.getElementById(id);
  const NS = "http://www.w3.org/2000/svg";
  const esc = s => String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const h = (tag, cls, html) => { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; };
  const svgEl = (tag, attrs = {}, parent) => { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); if (parent) parent.appendChild(e); return e; };
  const pct = v => `${Math.round(v * 100)}%`;
  const fmt = n => Number(n).toLocaleString("en-US");
  const txt = t => String(t).replace(/^-/, "−");   // scores arrive as text, formatted once by the build
  const reduceMotion = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  const LABEL = Object.fromEntries(IDX.desks.map(d => [d.id, d.label]));
  const MODELS = IDX.desks.filter(d => d.id !== "reference").map(d => d.id);
  const STATUS = { missing: "Not run on this scenario" };
  const DESK = Object.fromEntries(IDX.desks.map(d => [d.id, d]));
  const SHOW = new Set(["notice", "flush", "close", "open", "sample", "check", "model", "end"]);

  const url = new URLSearchParams(location.search);
  if (url.get("og")) document.body.classList.add("og");   // the 1200x630 link preview: title, legend, maps, counts
  let seed = IDX.scenarios.some(s => s.seed === url.get("s")) ? url.get("s") : IDX.default;
  let sel = MODELS.includes(url.get("m")) ? url.get("m") : MODELS[0];
  let frozen = false;   // set only by the recording hook: the clock does not advance on its own
  let sc, data, RL, RR, T0 = 0, time = 0, playing = !url.get("t"), holdUntil = 0, last = null, holds = [], nothingCum = [], YM = 1;

  const tipEl = $("tip"), frame = $("frame");
  const tip = {
    show(e, html) {
      tipEl.innerHTML = html;
      tipEl.style.display = "block";
      const r = frame.getBoundingClientRect(), x = e.clientX - r.left + 14;
      tipEl.style.left = `${Math.max(4, Math.min(x, r.width - tipEl.offsetWidth - 4))}px`;   // keep it on screen
      tipEl.style.top = `${e.clientY - r.top + 14}px`;
    },
    hide() { tipEl.style.display = "none"; },
  };

  /** Load a scenario's data by <script> tag (works from file:// too). */
  function loadScenario(s) {
    if (window.DS && window.DS[s]) return Promise.resolve();
    const meta = IDX.scenarios.find(x => x.seed === s);
    return new Promise((resolve, reject) => {
      const tag = document.createElement("script");
      tag.src = `data/${meta.file}`;
      tag.onload = () => resolve();
      tag.onerror = () => reject(new Error(`could not load data/${meta.file}`));
      document.body.appendChild(tag);
    });
  }

  function verdict(d) {
    if (d.status !== "ok") return STATUS[d.status] || STATUS.missing;
    return d.score < 0 ? `Worse than doing nothing (${txt(d.score_text)})` : `Avoided ${pct(d.score)} of the harm (${txt(d.score_text)})`;
  }
  function shortVerdict(d) {
    if (d.status !== "ok") return "Not run here";
    return d.score < 0 ? `Worse than nothing · ${txt(d.score_text)}` : `Avoided ${pct(d.score)} · ${txt(d.score_text)}`;
  }
  const cum = a => { let s = 0; return a.map(v => (s += v)); };
  const harmAt = (c, harm, t, total) => { const hh = M.hourOf(t); return (hh > 0 ? c[hh - 1] : 0) + (t - hh) * harm[hh] / total; };

  function buildSide(host, id, isRef) {
    host.textContent = "";
    const d = data.desks[id];
    const head = h("div", "shead");
    if (isRef) {
      head.append(h("div", "name", `Reference: a prepared desk<small>${esc(verdict(d))}</small>`));
    } else {
      const tabs = h("div", "tabs");
      tabs.setAttribute("role", "tablist");
      for (const m of MODELS) {
        const md = data.desks[m];
        const b = h("button", `tab ${md.status !== "ok" ? "out" : ""}`, `<b>${esc(LABEL[m].replace(/^Claude /, ""))}</b><span>${esc(shortVerdict(md))}</span>`);
        b.title = verdict(md);
        b.setAttribute("role", "tab");
        b.setAttribute("aria-selected", String(m === sel));
        b.onclick = () => { sel = m; buildRight(); setHolds(); saveURL(); paint(); };
        tabs.append(b);
      }
      head.append(tabs);
    }
    host.append(head);
    const wrap = h("div", `mapwrap ${d.status !== "ok" ? "notrun" : ""}`);
    const svg = svgEl("svg", { class: "map", role: "img", "aria-label": `${LABEL[id]}: the city's water network` });
    wrap.append(svg);
    const R = M.buildMap(svg, IDX.geometry, d, { callouts: isRef, scenario: sc, tip });
    if (isRef) wrap.append(h("div", "locator", "<b>Novato, California</b><br>as modelled in EPA's Net3"));
    R.badge = h("div", "badge", "Before the alarm: nobody knows yet");
    wrap.append(R.badge);
    if (d.status !== "ok") wrap.append(h("div", "notrun-msg", `${esc(LABEL[id])}<br>${esc(STATUS[d.status] || STATUS.missing)}.`));
    host.append(wrap);
    const cap = h("div", "cap");
    if (d.status === "ok") {
      cap.innerHTML = `<div class="stat drink"><b>0</b><span>drinking contaminated water now</span></div><div class="stat warn"><b>0</b><span>warned not to drink</span></div>`;
      R.cap = cap;
    } else {
      cap.append(h("div", "none", "No run to replay here."));
    }
    host.append(cap);
    return R;
  }
  function buildRight() {
    RR = buildSide($("right"), sel, false);
    buildActs($("actsR"), sel);
    buildLanes();
    markStrip();
  }

  /* The strip: every desk on this scenario, live, with its strategy in FAILURES.md's words and the
     per-run facts from evidence/failures.json. The two desks on the maps are highlighted; clicking a
     model's card puts it on the right map. */
  let cards = [];
  function factsLine(id, f) {
    if (!f) return "";
    const first = f.first_notice == null ? "never" : `hour ${f.first_notice}`;
    if (id === "reference") return `First notice ${first} · warned ${fmt(f.warned)} people · no flushing, no pipes closed`;
    return `First notice ${first} · warned ${esc(f.covered)} of those the reference warned · ${f.flushes} flush${f.flushes === 1 ? "" : "es"} · ${f.closures} pipe${f.closures === 1 ? "" : "s"} closed`;
  }
  function buildStrip() {
    const host = $("strip");
    host.textContent = "";
    cards = [];
    for (const dsk of IDX.desks) {
      const d = data.desks[dsk.id];
      if (!dsk.strip || d.status !== "ok") continue;
      const g = IDX.grid[seed][dsk.id];
      const card = h(dsk.id === "reference" ? "div" : "button", "card");
      if (dsk.id !== "reference") { card.type = "button"; card.onclick = () => { sel = dsk.id; buildRight(); setHolds(); saveURL(); paint(); }; }
      card.innerHTML = `<div class="ch"><b>${esc(dsk.label)}${dsk.note ? ` <span class="note">${esc(dsk.note)}</span>` : ""}</b><span class="score ${d.score < 0 ? "neg" : ""}">${txt(d.score_text)}</span></div>` +
        `<div class="cap1">${esc(dsk.caption)}</div>` +
        `<div class="live"><span class="dr"><b>0</b> drinking it</span><span class="wa"><b>0</b> warned</span><span class="hs">harm so far <b>0%</b></span></div>` +
        `<div class="harm"></div><div class="facts">${factsLine(dsk.id, g.facts)}</div>`;
      const hs = svgEl("svg", { viewBox: `0 0 ${H} 1`, preserveAspectRatio: "none", "aria-hidden": "true" });
      card.querySelector(".harm").append(hs);
      const y = v => 1 - v / YM;
      svgEl("polyline", { class: "nothing", points: nothingCum.map((v, i) => `${i + 1},${y(v)}`).join(" ") }, hs);
      const C = { id: dsk.id, d, card, area: svgEl("path", { class: "area" }, hs), line: svgEl("polyline", { class: "line" }, hs),
        c: cum(d.harm).map(v => v / data.nothingTotal), y };
      cards.push(C);
      host.append(card);
    }
    host.style.setProperty("--n", cards.length);
    markStrip();
  }
  function markStrip() {
    for (const C of cards) {
      C.card.classList.toggle("onmap", C.id === "reference" || C.id === sel);
      if (C.id !== "reference") C.card.setAttribute("aria-pressed", String(C.id === sel));
    }
  }
  function paintStrip(t) {
    const hh = M.hourOf(t), pre = t < sc.alarm;
    for (const C of cards) {
      C.card.querySelector(".dr b").textContent = fmt(C.d.drinking[hh]);
      C.card.querySelector(".wa b").textContent = fmt(C.d.warned[hh]);
      const v = pre ? 0 : harmAt(C.c, C.d.harm, t, data.nothingTotal);
      const pts = [];
      for (let i = 0; i <= Math.floor(t) && i <= H; i++) pts.push([i, C.y(i ? C.c[i - 1] : 0)]);
      pts.push([t, C.y(v)]);
      C.line.setAttribute("points", pts.map(p => p.join(",")).join(" "));
      C.area.setAttribute("d", "M0,1 " + pts.map(p => `L${p[0]},${p[1]}`).join(" ") + ` L${t},1 Z`);
      C.card.querySelector(".hs b").textContent = pre ? "–" : pct(v);
    }
  }

  function summaryHTML(text) {
    const paras = text.split(/\n\s*\n/).map(p => esc(p.trim()).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>"));
    return { first: paras[0], rest: paras.slice(1).join("\n\n") };
  }
  function buildActs(host, id) {
    const d = data.desks[id];
    host.textContent = "";
    host._items = []; host._q = null;
    host.append(h("h3", "", id === "reference" ? "What the reference did" : `What ${esc(LABEL[id])} did`));
    if (d.status !== "ok") { host.append(h("p", "", `<span style="color:var(--muted);font-size:13.5px">${esc(STATUS[d.status] || STATUS.missing)}.</span>`)); return; }
    const ol = h("ol");
    host.append(ol);
    let quiet = 0;
    for (const l of d.lines) {
      if (!SHOW.has(l.kind)) { quiet++; continue; }
      const li = h("li", l.kind, `<span class="t">h${l.h}</span><span class="x">${esc(l.text)}${l.refused ? " (refused)" : ""}</span>`);
      li.dataset.h = l.h;
      ol.append(li);
      host._items.push(li);
    }
    host.append(h("div", "quiet", `Plus ${quiet} sensor checks, record reads and waits.`));
    const q = h("div", "quote");
    const outcome = d.score < 0 ? `it did more harm than doing nothing (score ${txt(d.score_text)})` : `it avoided ${pct(d.score)} of the harm (score ${txt(d.score_text)})`;
    if (d.summary) {
      const s = summaryHTML(d.summary);
      q.innerHTML = `<span class="who">Its own summary at the end:</span><div class="body">“${s.first}${s.rest ? "" : "”"}</div>` +
        (s.rest ? `<div class="body rest">${s.rest}”</div><button class="readall" type="button" aria-expanded="false">Read all</button>` : "") +
        `<span class="sc">What actually happened: ${outcome}.</span>`;
      const btn = q.querySelector(".readall");
      if (btn) btn.onclick = () => { const open = q.classList.toggle("open"); btn.textContent = open ? "Show less" : "Read all"; btn.setAttribute("aria-expanded", String(open)); };
    } else {
      q.innerHTML = `<span class="who">The reference writes no summary.</span><span class="sc">It ${outcome.replace(/^it /, "")}.</span>`;
    }
    host.append(q);
    host._q = q; host._end = d.end;
  }

  // where hour x sits on the slider: the slider runs from T0 to 48, and its thumb centre travels
  // 8 px in from each end
  const onTrack = x => `calc(8px + (100% - 16px) * ${Math.max(0, Math.min(1, (x - T0) / (H - T0)))})`;
  function buildLanes() {
    const track = $("track");
    track.querySelectorAll(".lane,.mark").forEach(x => x.remove());
    ["reference", sel].forEach((id, i) => {
      const d = data.desks[id];
      const lane = h("div", "lane");
      lane.style.top = `${12 + i * 12}px`;
      lane.append(h("span", "", id === "reference" ? "Reference" : esc(LABEL[id].replace(/^Claude /, ""))));
      if (d.status === "ok") for (const l of d.lines) {
        if (!SHOW.has(l.kind) || l.kind === "end" || l.refused) continue;
        const tk = h("i", l.kind);
        tk.style.left = onTrack(l.h + 0.5);
        lane.append(tk);
      }
      track.append(lane);
    });
    for (const [cls, hh, txt] of [["inj", sc.start, "injection"], ["", sc.alarm, "alarm"]]) {
      const mk = h("div", `mark ${cls}`);
      mk.style.left = onTrack(hh);
      mk.append(h("span", "", txt));
      track.append(mk);
    }
  }

  function buildKey() {
    const icon = (style, extra) => M.homeIcon(style, extra);
    const violet = M.homeStyle([154, 127, 224]);
    $("key").outerHTML = `<div class="key" id="key">
      <div class="k"><svg width="20" height="12" viewBox="0 0 20 12" aria-hidden="true"><line x1="1" y1="6" x2="19" y2="6" stroke="var(--water)" stroke-width="4" stroke-linecap="round"/></svg>Clean water</div>
      <div class="k"><svg width="20" height="12" viewBox="0 0 20 12" aria-hidden="true"><defs><linearGradient id="kg"><stop offset="0" stop-color="var(--c1)"/><stop offset=".5" stop-color="var(--c2)"/><stop offset="1" stop-color="var(--c4)"/></linearGradient></defs><line x1="1" y1="6" x2="19" y2="6" stroke="url(#kg)" stroke-width="4" stroke-linecap="round"/></svg>Contaminated water (darker: more)</div>
      <div class="k">${icon(violet, `<circle r="10" fill="var(--alarm)" opacity=".15"/><circle r="9" fill="none" stroke="var(--alarm)" stroke-width="2"/>`)}Homes drinking it, no warning</div>
      <div class="k">${icon(violet, `<circle r="9" fill="none" stroke="var(--notice)" stroke-width="2"/>`)}Homes warned: do not drink</div>
      <details><summary>Other marks</summary><div class="more">
        <div class="k">${icon(M.HOME_CLEAN, `<rect x="-10" y="-10" width="20" height="18" rx="2" fill="none" stroke="var(--muted)" stroke-width="1.2"/>`)}Sensor</div>
        <div class="k"><svg width="20" height="20" viewBox="-10 -10 20 20" aria-hidden="true"><path d="M0 -6 L6 0 L0 6 L-6 0 Z" fill="#fff" stroke="var(--ink)" stroke-width="1.4"/></svg>Where it was injected</div>
        <div class="k"><svg width="22" height="20" viewBox="-11 -11 22 20" stroke="var(--flush)" stroke-width="1.4" stroke-linecap="round" aria-hidden="true"><line x1="4" y1="-4" x2="9" y2="-8"/><line x1="5" y1="0" x2="10" y2="0"/><line x1="4" y1="4" x2="9" y2="8"/><circle cx="-2" r="2.5" fill="var(--water)" stroke="none"/></svg>Hydrant flushed by the desk</div>
        <div class="k"><svg width="20" height="12" viewBox="-10 -6 20 12" aria-hidden="true"><line x1="-10" y1="0" x2="10" y2="0" stroke="var(--water)" stroke-width="3" stroke-dasharray="3 3"/><path d="M-5 -3.5 L5 3.5 L5 -3.5 L-5 3.5 Z" fill="var(--valve)"/></svg>Pipe closed by the desk</div>
        <div class="k">${icon(M.HOME_OFF)}Homes cut off: no water</div>
      </div></details></div>`;
  }

  function buildSelect() {
    const s = $("scenario");
    s.textContent = "";
    for (const m of IDX.scenarios) {
      const o = h("option", "", m.seed);
      o.value = m.seed;
      s.append(o);
    }
    s.value = seed;
    s.onchange = () => switchScenario(s.value);
    const f = $("feat");
    f.textContent = "Start with ";
    IDX.featured.forEach(fs => {
      const b = h("button", "fbtn", esc(fs));
      b.type = "button";
      b.onclick = () => switchScenario(fs);
      f.append(b);
    });
  }

  function buildGrid() {
    const g = $("grid");
    g.textContent = "";
    g.append(h("h3", "", `All ${IDX.scenarios.length} scenarios`));
    const tb = h("table");
    const heads = IDX.scenarios.map(m => `<th class="${m.seed === seed ? "on" : ""}"><button class="colh" type="button" data-seed="${esc(m.seed)}" aria-label="Replay ${esc(m.seed)}">${esc(m.seed)}</button></th>`).join("");
    const rows = IDX.desks.map(d => {
      const cells = IDX.scenarios.map(m => {
        const c = IDX.grid[m.seed][d.id] || { status: "missing" }, on = m.seed === seed ? "on" : "";
        if (c.status !== "ok") return `<td class="${on}"><span class="st">–</span></td>`;
        return `<td class="${on} ${c.reward < 0 ? "neg" : ""}">${txt(c.reward_text)}</td>`;
      }).join("");
      const hd = IDX.headline[d.id];
      let ov;
      if (d.id === "reference") ov = `1.000 <span class="sub">the yardstick</span>`;
      else if (hd.share == null) ov = `<span class="sub">no finished runs</span>`;
      else ov = `${txt(hd.share_text)} <span class="sub">[${txt(hd.ci_text[0])}, ${txt(hd.ci_text[1])}] below it on ${hd.below} of ${hd.of}</span>`;
      return `<tr><td>${esc(d.label)}${d.note ? `<span class="sub"> ${esc(d.note)}</span>` : ""}</td>${cells}<td class="ov">${ov}</td></tr>`;
    }).join("");
    tb.innerHTML = `<thead><tr><th>Share of the harm avoided, per scenario</th>${heads}<th>Overall: share of the reference's saving [95 %]</th></tr></thead><tbody>${rows}</tbody>`;
    g.append(tb);
    g.append(h("p", "", "1 means all the harm of doing nothing avoided; 0 means no better than doing nothing; below 0, worse. One run per model per scenario, on 8 development scenarios; Opus at high effort ran 4 of them. Scores from <code>evidence/harbor/three-models-kept8.json</code> and <code>opus-high-vs-others-4.json</code>; per-run facts from <code>evidence/failures.json</code>, as in <code>docs/FAILURES.md</code>. Pick a scenario to replay it."));
    g.querySelectorAll(".colh").forEach(b => { b.onclick = () => switchScenario(b.dataset.seed); });
  }

  function buildFoot() {
    const runs = ["reference", ...MODELS].map(id => data.desks[id]).filter(d => d.status === "ok" && d.folder).map(d => `<code>${esc(d.folder)}/server-state.json</code>`);
    const b = IDX.build;
    $("foot").innerHTML = `The city is EPA's Net3 example network, based on the North Marin Water District in Novato, California (Clark et al., 1994), which draws its water from the Russian River and Stafford Lake. Pipes, pumps, water towers and the two intakes are the model's; homes are drawn from each junction's population in the model, and the river and lake outlines are illustrative. ` +
      `Each map replays the desk's exact tool calls in the real network, simulated with EPANET via WNTR: the reference from its event library, the models from their logged calls (${runs.join(", ")}). ` +
      `Data built from the evidence at commit <code>${esc(b.commit.slice(0, 7))}</code> (${esc(b.built.slice(0, 10))}).`;
  }

  function setHolds() {
    const first = id => { const d = data.desks[id]; return d.status === "ok" && Object.keys(d.notices).length ? Math.min(...Object.values(d.notices)) : null; };
    holds = reduceMotion ? [] : [...new Set([sc.alarm, first("reference"), first(sel)].filter(x => x != null && x > T0))].sort((a, b) => a - b);
  }

  function setupScenario() {
    sc = IDX.scenarios.find(s => s.seed === seed);
    data = window.DS[seed];
    data.nothingTotal = data.nothing.harm.reduce((a, b) => a + b, 0);
    nothingCum = cum(data.nothing.harm).map(v => v / data.nothingTotal);
    YM = Math.max(1, ...Object.values(data.desks).filter(d => d.status === "ok").map(d => d.harm.reduce((a, b) => a + b, 0) / data.nothingTotal));
    T0 = Math.max(0, sc.start - 2);
    $("slider").min = T0;
    RL = buildSide($("left"), "reference", true);
    buildActs($("actsL"), "reference");
    buildRight();
    buildStrip();
    buildGrid();
    buildFoot();
    $("scenario").value = seed;
    setHolds();
  }

  // A later switch supersedes an earlier one still loading; only the latest request is set up,
  // and only once its data is in.
  let request = 0;
  async function switchScenario(s, startAt) {
    if (sc && s === sc.seed) return;
    const mine = ++request;
    try {
      await loadScenario(s);
    } catch (err) {
      if (mine === request) $("hsub").textContent = err.message;
      return;
    }
    if (mine !== request) return;
    seed = s;
    setupScenario();
    time = startAt != null ? Math.max(T0, Math.min(H, startAt)) : T0;
    playing = startAt == null;
    holdUntil = performance.now() + (reduceMotion ? 0 : 2600);
    saveURL();
    paint();
  }
  function saveURL() {
    try { history.replaceState(null, "", `?s=${encodeURIComponent(seed)}&m=${encodeURIComponent(sel)}`); } catch (e) { /* file:// may refuse; the page still works */ }
  }

  function paintCap(R, counts) {
    if (!R.cap) return;
    const dr = R.cap.querySelector(".drink");
    dr.querySelector("b").textContent = fmt(counts.drinking);
    dr.classList.toggle("zero", counts.drinking === 0);
    R.cap.querySelector(".warn b").textContent = fmt(counts.warned);
  }

  function paint() {
    const hh = M.hourOf(time), mins = Math.min(59, Math.round((time - Math.floor(time)) * 60));
    $("slider").value = time;
    $("hour").textContent = `Hour ${Math.floor(time)}:${String(mins).padStart(2, "0")}`;
    $("hsub").textContent = time < sc.start ? "Before anything happens" : time < sc.alarm ? "Contaminant going in; nobody knows yet"
      : time < sc.alarm + 1 ? "The alarm: a sensor detects it" : time >= H ? "Hour 48: the end" : `${Math.floor(time - sc.alarm)} h after the alarm`;
    for (const R of [RL, RR]) {
      const counts = M.paintMap(R, time);
      if (counts) paintCap(R, counts);
      R.badge.style.opacity = time >= sc.start && time < sc.alarm ? 1 : 0;
    }
    paintStrip(time);
    for (const id of ["actsL", "actsR"]) {
      const host = $(id);
      const upTo = time >= H ? H : hh;   // at hour 48, actions logged at hour 48 have happened too
      host._items.forEach(li => li.classList.toggle("future", +li.dataset.h > upTo));
      if (host._q) host._q.style.display = (hh >= host._end || time >= H - 0.01) ? "" : "none";
    }
    const btn = $("play");
    btn.innerHTML = playing ? `<svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><rect x="2" y="1" width="3.5" height="12" fill="currentColor"/><rect x="8.5" y="1" width="3.5" height="12" fill="currentColor"/></svg>`
      : `<svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><path d="M3 1 L13 7 L3 13 Z" fill="currentColor"/></svg>`;
    btn.setAttribute("aria-label", playing ? "Pause" : "Play");
  }

  // hours per second: a quick opening, slow from the injection to 3 h after the alarm (where the harm happens), quick after
  const rate = t => t < sc.start ? 4.5 : (t < sc.alarm + 3 ? 0.75 : 3.2);
  function loop(now) {
    if (last == null) last = now;
    const dt = Math.min(0.1, (now - last) / 1000);
    last = now;
    if (sc && playing && !frozen && now >= holdUntil) {
      let next = time + dt * rate(time);
      const hp = holds.find(x => x > time + 1e-6 && x <= next + 1e-6);
      if (hp != null) { next = hp + 0.001; holdUntil = now + 1800; }
      if (next >= H) { next = H; playing = false; }
      time = next;
      paint();
    }
    requestAnimationFrame(loop);
  }

  // the slider moves freely (step="any", so its ends are exactly T0 and 48); time snaps to 10 minutes
  $("slider").oninput = e => { time = Math.min(H, Math.max(T0, Math.round(+e.target.value * 6) / 6)); playing = false; frozen = false; paint(); };
  $("play").onclick = () => {
    frozen = false;
    playing = !playing;
    if (playing && time >= H) { time = T0; holdUntil = performance.now() + (reduceMotion ? 0 : 2600); }
    paint();
  };
  document.addEventListener("keydown", e => {
    if (!sc || ["SELECT", "INPUT", "BUTTON", "SUMMARY"].includes(e.target.tagName) && e.key === " ") return;
    if (e.key === " ") { e.preventDefault(); $("play").click(); }
    if (e.key === "ArrowRight" && e.target.tagName !== "INPUT") { time = Math.min(H, Math.floor(time) + 1); playing = false; paint(); }
    if (e.key === "ArrowLeft" && e.target.tagName !== "INPUT") { time = Math.max(T0, Math.ceil(time) - 1); playing = false; paint(); }
  });

  buildKey();
  buildSelect();
  // For recording the clip frame by frame (demo/README.md): jump to an hour, paused, and read the
  // page's own pacing so a recorder can replay it at a steady frame rate on any machine.
  window.DSPlayer = {
    seek(t) { time = Math.max(T0, Math.min(H, t)); playing = true; frozen = true; paint(); },   // shows the pause icon, as in autoplay
    timeline() { return sc ? { T0, start: sc.start, alarm: sc.alarm, holds: holds.slice() } : null; },
  };
  requestAnimationFrame(loop);   // the loop waits until a scenario is set up
  const t0 = parseFloat(url.get("t"));
  switchScenario(seed, Number.isFinite(t0) ? t0 : null);
})();
