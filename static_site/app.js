// GitHub Pages version of the CSK dashboard.
// The page (index.html) and data.json are made by static_site/build.py from the Dash app.
// This file does in the browser what app.py's callbacks do on the server: when a control changes,
// it redraws that tab. Season-only charts come ready-made from app.py; the slider/filter charts
// and the tables are rebuilt here with the same rules.

(async function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  let D;
  try {
    D = await (await fetch(`data.json?v=${document.body.dataset.version || ""}`)).json();
  } catch (err) {
    document.querySelector(".masthead").insertAdjacentHTML("beforeend",
      '<p class="finding">The data file did not load. Refresh the page to try again.</p>');
    return;
  }
  const C = D.colors;

  // ---------------------------------------------------------------- controls (same ids as app.py)
  function value(id) {
    const el = $(id);
    if (el.tagName === "SELECT") return el.value;
    if (el.type === "range") return Number(el.value);
    if (el.querySelector("input[type=radio]")) return el.querySelector("input:checked").value;
    return el.querySelector("input:checked") !== null;          // checklist: ticked or not
  }

  function setSlider(id, v) {
    const el = $(id);
    el.value = v;
    el.closest(".slider").querySelector("output").textContent = el.value;
  }

  // ---------------------------------------------------------------- tables
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  // same rule as app.py's column_spec: whole numbers stay whole, otherwise 1 or 2 decimals
  function decimalsFor(rows, col) {
    let d = 0;
    for (const r of rows) {
      const v = r[col];
      if (typeof v !== "number") continue;
      if (Math.abs(v - Math.round(v)) > 1e-9) d = Math.max(d, 1);
      if (Math.abs(v * 10 - Math.round(v * 10)) > 1e-6) return 2;
    }
    return d;
  }

  function renderTable(id, rows, cols, opts = {}) {
    const host = $(id);
    const size = opts.pageSize || 10;
    const dec = {};
    cols.forEach((c) => { if (c.numeric) dec[c.id] = decimalsFor(rows, c.id); });
    let sortCol = null, dir = 1, page = 0;

    const fmt = (v, c) => {
      if (v === null || v === undefined) return "";
      if (c.numeric && typeof v === "number") return (dec[c.id] ? v.toFixed(dec[c.id]) : String(v)).replace(/^-/, "−");
      return String(v);
    };
    const sorted = () => {
      if (!sortCol) return rows;
      const numeric = cols.find((c) => c.id === sortCol).numeric;
      return [...rows].sort((a, b) => {
        const x = a[sortCol], y = b[sortCol];
        if (x == null) return y == null ? 0 : 1;      // blanks always last
        if (y == null) return -1;
        return (numeric ? x - y : String(x).localeCompare(String(y))) * dir;
      });
    };

    function draw() {
      const all = sorted();
      const pages = Math.max(1, Math.ceil(all.length / size));
      page = Math.min(page, pages - 1);
      let out = '<div class="table-scroll"><table class="data-table"><thead><tr>';
      for (const c of cols) {
        const state = sortCol === c.id ? (dir > 0 ? "ascending" : "descending") : "none";
        const arrow = state === "ascending" ? "▲" : state === "descending" ? "▼" : "";
        out += `<th scope="col" class="${c.numeric ? "num" : ""}" aria-sort="${state}"><button type="button" ` +
               `data-col="${esc(c.id)}">${esc(c.name)}<span class="sort" aria-hidden="true">${arrow}</span></button></th>`;
      }
      out += "</tr></thead><tbody>";
      const slice = all.slice(page * size, page * size + size);
      if (!slice.length) {
        out += `<tr><td colspan="${cols.length}" class="empty">No players pass these settings. ` +
               "Lower the minimum balls or untick the filter.</td></tr>";
      }
      for (const r of slice) {
        const rowClass = [r.team === "CSK" ? "csk" : "", opts.rowClass ? opts.rowClass(r) : ""].join(" ").trim();
        out += `<tr${rowClass ? ` class="${rowClass}"` : ""}>`;
        for (const c of cols) {
          const cls = [c.numeric ? "num" : "", c.id === "team" && r.team === "CSK" ? "strong" : "",
                       opts.cellClass ? opts.cellClass(r, c.id) : ""].join(" ").trim();
          out += `<td${cls ? ` class="${cls}"` : ""}>${esc(fmt(r[c.id], c))}</td>`;
        }
        out += "</tr>";
      }
      out += "</tbody></table></div>";
      if (pages > 1) {
        out += `<div class="pager"><button type="button" data-step="-1"${page === 0 ? " disabled" : ""}>Previous</button>` +
               `<span>Page ${page + 1} of ${pages}</span>` +
               `<button type="button" data-step="1"${page === pages - 1 ? " disabled" : ""}>Next</button></div>`;
      }
      host.innerHTML = out;
      host.querySelectorAll("th button").forEach((b) => {
        b.onclick = () => {
          if (sortCol === b.dataset.col) dir = -dir; else { sortCol = b.dataset.col; dir = 1; }
          page = 0; draw();
          host.querySelector(`th button[data-col="${CSS.escape(sortCol)}"]`).focus();
        };
      });
      host.querySelectorAll(".pager button").forEach((b) => {
        b.onclick = () => { page += Number(b.dataset.step); draw(); };
      });
    }
    draw();
  }

  // ---------------------------------------------------------------- charts
  // on a phone the title and the legend don't fit on one row, so the legend gets its own line
  const narrow = () => window.innerWidth < 640;
  function plot(id, fig) {
    let layout = fig.layout;
    if (narrow() && layout.showlegend !== false) {
      layout = { ...layout,
                 legend: { ...(layout.legend || {}), x: 0, xanchor: "left", xref: "paper", y: 1.02, yanchor: "bottom", yref: "paper" },
                 margin: { ...(layout.margin || {}), t: 104 } };
    }
    return Plotly.react($(id), fig.data, layout, D.config);
  }
  // brand yellow is pale on white, so CSK's dots get a navy ring (same as theme.finish in Python)
  const ring = (color) => (color === C.csk ? { color: C.navy, width: 1.5 } : { color: "#FFFFFF", width: 1.5 });
  // on a phone the name labels crowd the plot and stretch the axes; names stay in the hover box
  const nameMode = () => (narrow() ? "markers" : "markers+text");

  // pandas' default rank (ties share the average rank)
  function averageRank(values, v, descending) {
    let before = 0, same = 0;
    for (const x of values) {
      if (descending ? x > v : x < v) before++;
      else if (x === v) same++;
    }
    return before + (same + 1) / 2;
  }

  // ---- same helpers and sentences as app.py
  const signed = (x, d = 2) => (x >= 0 ? "+" : "\u2212") + Math.abs(x).toFixed(d);
  const ordinal = (n) => n + (n % 100 >= 10 && n % 100 <= 20 ? "th" : ({ 1: "st", 2: "nd", 3: "rd" }[n % 10] || "th"));

  // app.py's label_positions: put each name in a free spot around its dot; drop it if there is none
  // (CSK names always stay). Rough screen pixels for a chart about 1000 x 410.
  function labelPositions(xs, ys, labels, order, keep, reverseX, width = 1000, height = 410) {
    const out = xs.map(() => "top center");
    if (!xs.length) return out;
    const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
    const sx = width / (((x1 - x0) || 1) * 1.1), sy = height / (((y1 - y0) || 1) * 1.1);
    const placed = [];
    for (const i of order) {
      if (!labels[i]) continue;
      const px = reverseX ? (x1 - xs[i]) * sx : (xs[i] - x0) * sx;
      const py = (y1 - ys[i]) * sy;
      const w = 6.0 * labels[i].length + 4, h = 13, g = 7;
      const options = [
        ["top center", [px - w / 2, py - g - h, px + w / 2, py - g]],
        ["bottom center", [px - w / 2, py + g, px + w / 2, py + g + h]],
        ["middle right", [px + g, py - h / 2, px + g + w, py + h / 2]],
        ["middle left", [px - g - w, py - h / 2, px - g, py + h / 2]],
        ["top right", [px + 2, py - g - h, px + 2 + w, py - g]],
        ["top left", [px - 2 - w, py - g - h, px - 2, py - g]],
        ["bottom right", [px + 2, py + g, px + 2 + w, py + g + h]],
        ["bottom left", [px - 2 - w, py + g, px - 2, py + g + h]],
      ];
      const hits = (b) => placed.some((c) => b[0] < c[2] && c[0] < b[2] && b[1] < c[3] && c[1] < b[3]);
      const free = options.find(([, b]) => !hits(b));
      if (free) { out[i] = free[0]; placed.push(free[1]); }
      else if (keep[i]) placed.push(options[0][1]);
      else out[i] = null;
    }
    return out;
  }
  function placeNames(pts, xKey, yKey, reverseX) {
    const keys = [...pts.keys()];
    const keep = pts.map((p) => p.team === "CSK");
    const order = keys.filter((i) => keep[i]).concat(keys.filter((i) => !keep[i]));
    const pos = labelPositions(pts.map((p) => p[xKey]), pts.map((p) => p[yKey]), pts.map((p) => p.label), order, keep, reverseX);
    pts.forEach((p, i) => { p.pos = pos[i] || "top center"; if (!pos[i]) p.label = ""; });
  }

  function topTarget(best) {
    const t = best.find((r) => r.team !== "CSK");
    return t ? ` Best option outside CSK: ${t.batter} (${t.team}), strike rate ${t.strike_rate.toFixed(1)}.` : "";
  }
  function q2Finding(rows, s) {
    if (!rows.length) return "No batters pass these settings. Lower the minimum balls or untick the filter.";
    const t = rows[0];
    const bpo = t.balls_per_out == null ? "never dismissed" : `${t.balls_per_out.toFixed(1)} balls per dismissal`;
    const text = `${s}: the fastest finisher on this list is ${t.batter} (${t.team}), strike rate ${t.strike_rate.toFixed(1)} with ${bpo}.`;
    const i = rows.findIndex((r) => r.team === "CSK");
    return i < 0 ? `${text} No CSK batter makes this list.`
                 : `${text} CSK's best is ${rows[i].batter}, ${rows[i].strike_rate.toFixed(1)}, ${ordinal(i + 1)} of ${rows.length}.`;
  }
  function q3Finding(rows, s) {
    if (!rows.length) return "No bowlers pass these settings. Lower the minimum balls.";
    const t = rows[0];
    const text = `${s}: the top-ranked new-ball bowler is ${t.bowler} (${t.team}), economy ${t.economy.toFixed(2)} ` +
                 `with ${t.wkts} wickets in ${t.overs} overs.`;
    const i = rows.findIndex((r) => r.team === "CSK");
    return i < 0 ? `${text} No CSK bowler makes this list.` : `${text} CSK's best is ${rows[i].bowler}, ${ordinal(i + 1)} of ${rows.length}.`;
  }

  function leagueLines(layout, x, y) {
    const line = { type: "line", line: { dash: "dash", width: 1.5, color: C.ink2 } };
    const font = { size: 11, color: C.ink2 };
    layout.shapes.push({ ...line, xref: "paper", x0: 0, x1: 1, yref: "y", y0: y, y1: y });
    layout.annotations.push({ xref: "paper", x: 1, xanchor: "right", yref: "y", y, yanchor: "bottom",
                              text: `League average ${y}`, showarrow: false, font });
    layout.shapes.push({ ...line, yref: "paper", y0: 0, y1: 1, xref: "x", x0: x, x1: x });
    layout.annotations.push({ yref: "paper", y: 0, yanchor: "bottom", xref: "x", x, xanchor: "left", xshift: 4,
                              text: `League average ${x}`, showarrow: false, font });
  }

  // app.py's batter_scatter: balls per dismissal vs strike rate, CSK in gold, top 10 + CSK named
  function batterScatter(rows, yLabel, title) {
    const pts = rows.map((r) => ({ ...r, bpo: r.balls_per_out == null ? r.balls : r.balls_per_out }));
    const srs = pts.map((p) => p.strike_rate);
    pts.forEach((p) => { p.label = averageRank(srs, p.strike_rate, true) <= 10 || p.team === "CSK" ? p.batter : ""; });
    placeNames(pts, "bpo", "strike_rate", false);
    const trace = (name, color, keep) => {
      const d = pts.filter(keep);
      return {
        type: "scatter", mode: nameMode(), name, cliponaxis: false,
        x: d.map((p) => p.bpo), y: d.map((p) => p.strike_rate), text: d.map((p) => p.label),
        hovertext: d.map((p) => p.batter), customdata: d.map((p) => [p.team, p.runs, p.balls, p.outs]),
        textposition: d.map((p) => p.pos), textfont: { size: 10, color: C.ink2 },
        marker: { size: 10, color, line: ring(color) },
        hovertemplate: `<b>%{hovertext}</b> (%{customdata[0]})<br>${yLabel}: %{y}<br>Balls per dismissal: %{x}` +
                       "<br>%{customdata[1]} runs off %{customdata[2]} balls, %{customdata[3]} outs<extra></extra>",
      };
    };
    const layout = {
      template: D.template, title: { text: title }, height: 560, showlegend: true,
      xaxis: { title: { text: "Balls per dismissal" } }, yaxis: { title: { text: yLabel } },
      shapes: [], annotations: [],
    };
    if (rows.length) leagueLines(layout, rows[0].league_balls_per_out, rows[0].league_sr);
    return { data: [trace("Other teams", C.others, (p) => p.team !== "CSK"), trace("CSK", C.csk, (p) => p.team === "CSK")], layout };
  }

  // ---------------------------------------------------------------- the tabs (one function per callback in app.py)
  function renderQ1() {
    const s = value("q1-season");
    $("q1-finding").textContent = D.q1[s].finding;
    plot("q1-bar", D.q1[s].bar);
    plot("q1-trend", D.q1.trend);
    renderTable("q1-table", D.q1[s].table, D.columns.q1);
  }

  function renderQ1b() {
    const s = value("q1b-season"), min = value("q1b-min"), goodOnly = value("q1b-filter");
    plot("q1b-bar", D.q1b[s].bar);
    renderTable("q1b-csk", D.q1b[s].csk, D.columns["q1b-csk"], {
      pageSize: 12, cellClass: (r, c) => (c === "sr_vs_league" && r[c] < 0 ? "neg" : ""),
    });
    let best = D.q1b[s].best.filter((r) => r.balls >= min);
    if (goodOnly) best = best.filter((r) => r.gets_out_less === 1);
    $("q1b-summary").textContent = D.q1b[s].summary + topTarget(best);
    plot("q1b-scatter", batterScatter(best, "Strike rate against spin, overs 7–15",
                                      `Batters against spin in the middle overs, ${s}`));
    renderTable("q1b-table", best, D.columns.q1b, { pageSize: 15 });
  }

  function renderQ2() {
    const s = value("q2-season"), min = value("q2-min"), goodOnly = value("q2-filter");
    let rows = D.q2[s].filter((r) => r.balls >= min);
    if (goodOnly) rows = rows.filter((r) => r.gets_out_less === 1);
    $("q2-finding").textContent = q2Finding(rows, s);
    plot("q2-scatter", batterScatter(rows, "Strike rate in overs 16–20", `Death-overs batters, ${s}`));
    renderTable("q2-table", rows, D.columns.q2, { pageSize: 15 });
  }

  // same ranking as Q3_POWERPLAY_BOWLERS in queries.py: RANK() among the bowlers who pass the minimum
  function renderQ3() {
    const s = value("q3-season"), min = value("q3-min"), type = value("q3-type");
    const pool = D.q3[s].filter((r) => r.balls >= min).map((r) => ({
      ...r, econ: (r.runs * 6.0) / r.balls, dotp: (r.dots * 100.0) / r.balls, w4: (r.wkts * 24.0) / r.balls,
    }));
    const rank = (key, ascending) => {
      const vals = pool.map((p) => p[key]);
      pool.forEach((p) => { p[key + "Rank"] = 1 + vals.filter((v) => (ascending ? v < p[key] : v > p[key])).length; });
    };
    rank("econ", true); rank("dotp", false); rank("w4", false);
    pool.forEach((p) => { p.overall_rank = Math.round(((p.econRank + p.dotpRank + p.w4Rank) / 3) * 10) / 10; });
    pool.sort((a, b) => a.overall_rank - b.overall_rank || a.economy - b.economy);
    const df = type === "all" ? pool : pool.filter((p) => p.pace_or_spin === type);
    const ranks = df.map((p) => p.overall_rank);
    df.forEach((p) => { p.label = averageRank(ranks, p.overall_rank, false) <= 10 || p.team === "CSK" ? p.bowler : ""; });
    placeNames(df, "economy", "dot_pct", true);
    $("q3-finding").textContent = q3Finding(df, s);

    const maxW = Math.max(1, ...df.map((p) => p.wkts));
    const trace = (name, color, keep) => {
      const d = df.filter(keep);
      return {
        type: "scatter", mode: nameMode(), name, cliponaxis: false,
        x: d.map((p) => p.economy), y: d.map((p) => p.dot_pct), text: d.map((p) => p.label),
        hovertext: d.map((p) => p.bowler),
        customdata: d.map((p) => [p.team, p.style, p.overs, p.wkts, p.overall_rank]),
        textposition: d.map((p) => p.pos), textfont: { size: 10, color: C.ink2 },
        marker: { size: d.map((p) => p.wkts), sizemode: "area", sizeref: (2.0 * maxW) / (24 * 24), sizemin: 4,
                  color, line: ring(color) },
        hovertemplate: "<b>%{hovertext}</b> (%{customdata[0]}, %{customdata[1]})<br>Economy: %{x}<br>Dot ball %: %{y}" +
                       "<br>%{customdata[3]} wickets in %{customdata[2]} overs<br>Overall rank: %{customdata[4]}<extra></extra>",
      };
    };
    plot("q3-scatter", {
      data: [trace("Other teams", C.others, (p) => p.team !== "CSK"), trace("CSK", C.csk, (p) => p.team === "CSK")],
      layout: {
        template: D.template, title: { text: `Powerplay bowlers, ${s}` }, height: 560, showlegend: true,
        xaxis: { title: { text: "Economy, runs per over (better to the right)" }, autorange: "reversed" },
        yaxis: { title: { text: "Dot ball %" } },
      },
    });
    renderTable("q3-table", df, D.columns.q3, { pageSize: 15 });
  }

  function renderQ4() {
    const what = value("q4-what");
    $("q4-finding").textContent = D.q4[what].finding;
    plot("q4-bar", D.q4[what].bar);
    renderTable("q4-names", D.q4[what].names, D.columns["q4-names"], { pageSize: 9 });
    renderTable("q4-with", D.q4.with_without, D.columns["q4-with"], {
      pageSize: 20, rowClass: (r) => (r.missed < D.small_sample ? "muted" : ""),
    });
  }

  function renderQ5() {
    $("q5-finding").textContent = D.q5.finding;
    plot("q5-chepauk", D.q5.chepauk);
    plot("q5-venues", D.q5.venues);
    const type = value("q5-type"), s = value("q5-season"), min = value("q5-min"), goodOnly = value("q5-filter");
    let rows = D.q5.best[type][s].filter((r) => r.balls >= min);
    if (goodOnly) rows = rows.filter((r) => r.gets_out_less === 1);
    renderTable("q5-table", rows, D.columns.q5, { pageSize: 15 });
  }

  const renderers = { q1: renderQ1, q1b: renderQ1b, q2: renderQ2, q3: renderQ3, q4: renderQ4, q5: renderQ5 };

  // ---------------------------------------------------------------- tabs
  const tabs = [...document.querySelectorAll('[role="tab"]')];
  function show(tid, focus) {
    tabs.forEach((b) => {
      const on = b.dataset.tab === tid;
      b.setAttribute("aria-selected", on ? "true" : "false");
      b.tabIndex = on ? 0 : -1;
      if (on && focus) b.focus();
      // keep the selected tab visible when the tab bar scrolls sideways (phones)
      if (on) b.parentElement.scrollTo({ left: b.offsetLeft - 24, behavior: "smooth" });
    });
    document.querySelectorAll('[role="tabpanel"]').forEach((p) => { p.hidden = p.id !== `panel-${tid}`; });
    renderers[tid]();
    if (location.hash.slice(1) !== tid) history.replaceState(null, "", `#${tid}`);
  }
  // switching tabs while scrolled down: bring the top of the new tab into view under the tab bar
  const tabbar = document.querySelector(".tabbar");
  const toTabTop = () => {
    const y = tabbar.parentElement.getBoundingClientRect().top + window.scrollY;
    if (window.scrollY > y) window.scrollTo({ top: y });
  };
  tabs.forEach((b, i) => {
    b.addEventListener("click", () => { show(b.dataset.tab); toTabTop(); });
    b.addEventListener("keydown", (e) => {
      const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
      if (step) { e.preventDefault(); show(tabs[(i + step + tabs.length) % tabs.length].dataset.tab, true); }
    });
  });

  // ---------------------------------------------------------------- controls -> redraw that tab
  for (const [tid, render] of Object.entries(renderers)) {
    const panel = $(`panel-${tid}`);
    let frame = 0;
    const redraw = () => { cancelAnimationFrame(frame); frame = requestAnimationFrame(render); };
    panel.addEventListener("change", (e) => {
      // like app.py: picking a season resets that tab's "minimum balls" slider
      if (e.target.tagName === "SELECT" && D.min_defaults[tid] && $(`${tid}-min`)) {
        const [all, one] = D.min_defaults[tid];
        setSlider(`${tid}-min`, e.target.value === D.all ? all : one);
      }
      redraw();
    });
    panel.addEventListener("input", (e) => {
      if (e.target.type === "range") { setSlider(e.target.id, e.target.value); redraw(); }
    });
  }

  // links like .../#q3 open that tab, also when only the # part of the address changes
  window.addEventListener("hashchange", () => {
    const tid = location.hash.slice(1);
    if (renderers[tid]) show(tid);
  });

  const start = location.hash.slice(1);
  show(renderers[start] ? start : "q1");
})();
