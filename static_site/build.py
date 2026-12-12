# Builds the GitHub Pages version of the dashboard into _site/
#   python static_site/build.py
#
# GitHub Pages can only serve files, not run Python, so this script runs the Dash app's own code once:
#  - the page is generated from app.layout (same headings, notes and controls as the Dash app)
#  - charts that only change with the season come straight from app.py's callbacks
#  - query results go into data.json, and static_site/app.js redraws the slider/filter charts
#    and tables in the browser with the same rules as app.py

import hashlib
import html as h
import json
import math
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import plotly.graph_objects as go   # noqa: E402
import plotly.offline as po          # noqa: E402

import app as A                      # noqa: E402
import queries as q                  # noqa: E402
import theme as T                    # noqa: E402

OUT = ROOT / "_site"
SITE_URL = "https://adityapathak2004.github.io/csk-ipl-dashboard/"
DESCRIPTION = ("IPL 2024-2026 ball by ball: where Chennai Super Kings fall behind the rest of the league, "
               "and which players could close the gap at the auction.")
TAB_IDS = ["q1", "q1b", "q2", "q3", "q4", "q5"]


# ------------------------------------------------------------------ data
def fig_json(fig):
    return json.loads(fig.to_json())


def records(df):
    return json.loads(df.to_json(orient="records"))   # NaN -> null


def no_nan(rows):
    """blank cells come out of pandas as NaN, which isn't valid JSON - make them null"""
    return [{k: (None if isinstance(v, float) and math.isnan(v) else v) for k, v in r.items()} for r in rows]


def table_parts(component):
    """rows + column specs out of the table component a callback returns"""
    dt = component.children
    cols = [{"id": c["id"], "name": c["name"], "numeric": c.get("type") == "numeric"} for c in dt.columns]
    return no_nan(dt.data), cols


def build_data():
    data = {"seasons": A.SEASONS, "all": q.ALL_SEASONS, "min_defaults": A.MIN_DEFAULTS,
            "small_sample": A.SMALL_SAMPLE, "config": T.GRAPH_CONFIG,
            "template": fig_json(go.Figure())["layout"]["template"],
            "colors": {"ink": T.INK, "ink2": T.INK_2, "csk": T.YELLOW, "others": T.NAVY, "navy": T.NAVY,
                       "grey": T.GREY, "hairline": T.HAIRLINE},
            "q1": {}, "q1b": {}, "q2": {}, "q3": {}, "q4": {}, "q5": {"best": {"spin": {}, "pace": {}}},
            "columns": {}}

    for s in A.SEASONS:
        _, bar, trend, tbl = A.update_q1(s)
        rows, cols = table_parts(tbl)
        data["q1"][s] = {"bar": fig_json(bar), "table": rows, "finding": A.update_q1(s)[0]}
        data["q1"]["trend"] = fig_json(trend)
        data["columns"]["q1"] = cols

        _, bar, csk, _, best_tbl = A.update_q1b(s, A.MIN_DEFAULTS["q1b"][0], [])
        summary = A.q1b_summary(q.run(q.Q1B_MIDDLE_BY_TYPE, season=s), s)   # app.js adds the best option
        rows, cols = table_parts(csk)
        data["columns"]["q1b-csk"] = cols
        data["columns"]["q1b"] = table_parts(best_tbl)[1]
        data["q1b"][s] = {"summary": summary, "bar": fig_json(bar), "csk": rows,
                          "best": records(q.run(q.Q5_BEST_VS_TYPE, bowl_type="spin", phase="Middle",
                                                season=s, min_balls=1))}

        data["q2"][s] = records(q.run(q.Q2_DEATH_BATTERS, season=s, min_balls=1))
        data["columns"]["q2"] = table_parts(A.update_q2(s, 60, [])[2])[1]

        # powerplay ranks depend on who passes the minimum, so app.js re-ranks in the browser.
        # it needs exact balls and dot balls for that: overs and dot % are rounded, but precisely
        # enough to get them back (fewer than 1,000 balls per bowler)
        pp = q.run(q.Q3_POWERPLAY_BOWLERS, season=s, min_balls=1)
        pp["balls"] = (pp.overs * 6).round().astype(int)
        pp["dots"] = (pp.dot_pct * pp.balls / 100).round().astype(int)
        data["q3"][s] = records(pp)
        data["columns"]["q3"] = table_parts(A.update_q3(s, 120, "all")[2])[1]

        for bt in ("spin", "pace"):
            data["q5"]["best"][bt][s] = records(q.run(q.Q5_BEST_VS_TYPE, bowl_type=bt, season=s, min_balls=1))

    finding, f1, f2, best_tbl = A.update_q5("spin", q.ALL_SEASONS, 60, [])
    data["q5"]["chepauk"], data["q5"]["venues"], data["q5"]["finding"] = fig_json(f1), fig_json(f2), finding
    data["columns"]["q5"] = table_parts(best_tbl)[1]

    for what in ("runs", "wickets"):
        finding, fig, names, ww = A.update_q4(what)
        rows, cols = table_parts(names)
        data["q4"][what] = {"bar": fig_json(fig), "names": rows, "finding": finding}
        data["columns"]["q4-names"] = cols
        data["q4"]["with_without"], data["columns"]["q4-with"] = table_parts(ww)
    return data


# ------------------------------------------------------------------ page (generated from app.layout)
def esc(x):
    return h.escape(str(x), quote=True)


def css(style):
    """React-style dict -> CSS text: {"backgroundColor": "red"} -> "background-color:red" """
    return ";".join(re.sub(r"[A-Z]", lambda m: "-" + m.group(0).lower(), k) + f":{v}" for k, v in style.items())


def attrs(c, extra_class=""):
    """every HTML attribute the Dash component sets: id, class, style, title, role, aria-*, data-*"""
    props = c.to_plotly_json()["props"]
    out = []
    if props.get("id"):
        out.append(f'id="{esc(props["id"])}"')
    cls = " ".join(x for x in [props.get("className"), extra_class] if x)
    if cls:
        out.append(f'class="{esc(cls)}"')
    if props.get("style"):
        out.append(f'style="{esc(css(props["style"]))}"')
    for key, value in props.items():
        if key in ("title", "role", "href", "target", "rel") or key.startswith(("aria-", "data-")):
            out.append(f'{key}="{esc(value)}"')
    return (" " + " ".join(out)) if out else ""


def options(opts):
    return [(o, o) if not isinstance(o, dict) else (o["value"], o["label"].strip()) for o in opts]


def render(c):
    if c is None:
        return ""
    if isinstance(c, (list, tuple)):
        return "".join(render(x) for x in c)
    if isinstance(c, (str, int, float)):
        return esc(c)
    kind, ns = type(c).__name__, getattr(c, "_namespace", "")

    if ns == "dash_html_components":
        tag = kind.lower()
        return f"<{tag}{attrs(c)}>{render(getattr(c, 'children', None))}</{tag}>"

    if kind == "Graph":
        return f'<div{attrs(c, "graph")}></div>'
    if kind == "Dropdown":
        opts = "".join(f'<option value="{esc(v)}"{" selected" if v == c.value else ""}>{esc(l)}</option>'
                       for v, l in options(c.options))
        return f'<select{attrs(c)} aria-label="Season">{opts}</select>'
    if kind == "Slider":
        span = c.max - c.min
        marks = "".join(f'<span style="left:{100 * (float(m) - c.min) / span:.2f}%">{esc(t)}</span>'
                        for m, t in (c.marks or {}).items())
        return (f'<div class="slider"><div class="slider-track"><input type="range"{attrs(c)} min="{c.min}" '
                f'max="{c.max}" step="{c.step}" value="{c.value}"><div class="slider-marks">{marks}</div></div>'
                f'<output for="{esc(c.id)}">{c.value}</output></div>')
    if kind in ("RadioItems", "Checklist"):
        typ = "radio" if kind == "RadioItems" else "checkbox"
        chosen = c.value if isinstance(c.value, list) else [c.value]
        items = "".join(f'<label><input type="{typ}" name="{esc(c.id)}" value="{esc(v)}"'
                        f'{" checked" if v in chosen else ""}> {esc(l)}</label>' for v, l in options(c.options))
        return f'<div id="{esc(c.id)}" class="choices">{items}</div>'
    if kind == "Tabs":
        buttons, panels = [], []
        for i, (tab, tid) in enumerate(zip(c.children, TAB_IDS)):
            sel = i == 0
            buttons.append(f'<button role="tab" id="tab-{tid}" aria-controls="panel-{tid}" '
                           f'aria-selected="{"true" if sel else "false"}" data-tab="{tid}">{esc(tab.label)}</button>')
            panels.append(f'<div role="tabpanel" id="panel-{tid}" aria-labelledby="tab-{tid}"'
                          f'{"" if sel else " hidden"}>{render(tab.children)}</div>')
        return f'<nav class="tabbar" role="tablist">{"".join(buttons)}</nav>{"".join(panels)}'
    raise ValueError(f"build.py doesn't know how to draw a {kind}")


PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#1D418C">
<title>Where is CSK losing ground? CSK auction report</title>
<meta name="description" content="{description}">
<link rel="icon" href="favicon.ico" sizes="32x32">
<meta property="og:type" content="website">
<meta property="og:title" content="Where is CSK losing ground?">
<meta property="og:description" content="{description}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{url}og.png">
<meta name="twitter:card" content="summary_large_image">
<link rel="stylesheet" href="style.css?v={version}">
<script src="plotly.min.js?v={plotly_version}" defer></script>
<script src="app.js?v={version}" defer></script>
</head>
<body class="static" data-version="{version}">
{body}
</body>
</html>
"""


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    data_json = json.dumps(build_data(), separators=(",", ":"), allow_nan=False)
    plotly_js = po.get_plotlyjs()                                           # same Plotly as the Dash app
    app_js = Path(__file__).with_name("app.js").read_text(encoding="utf-8")
    style = (ROOT / "assets" / "style.css").read_text(encoding="utf-8")
    # browsers cache GitHub Pages files for ~10 minutes; a fingerprint of the content in every link
    # makes them fetch the new files as soon as a build changes anything
    version = hashlib.sha1((data_json + app_js + style).encode()).hexdigest()[:10]
    plotly_version = hashlib.sha1(plotly_js.encode()).hexdigest()[:10]
    page = (PAGE.replace("{description}", esc(DESCRIPTION)).replace("{url}", SITE_URL)
            .replace("{version}", version).replace("{plotly_version}", plotly_version)
            .replace("{body}", render(A.app.layout)))
    (OUT / "index.html").write_text(page, encoding="utf-8")
    (OUT / "data.json").write_text(data_json, encoding="utf-8")
    (OUT / "plotly.min.js").write_text(plotly_js, encoding="utf-8")
    (OUT / "style.css").write_text(style, encoding="utf-8")
    shutil.copytree(ROOT / "assets" / "fonts", OUT / "fonts")
    (OUT / "app.js").write_text(app_js, encoding="utf-8")
    shutil.copy(ROOT / "assets" / "favicon.ico", OUT / "favicon.ico")
    shutil.copy(ROOT / "docs" / "screenshot.png", OUT / "og.png")   # picture shown when the link is shared
    (OUT / ".nojekyll").write_text("")
    for f in sorted(OUT.iterdir()):
        size = f.stat().st_size if f.is_file() else sum(x.stat().st_size for x in f.iterdir())
        print(f"{f.name:16s} {size / 1024:8.0f} KB")


if __name__ == "__main__":
    main()
