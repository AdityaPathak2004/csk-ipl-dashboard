# Builds the GitHub Pages copy of the dashboard into _site/, using Python only.
#
#   python static_site/build.py
#
# GitHub Pages serves files and cannot run Python, so this script runs the Dash app's own code ahead of time:
#  - the page is generated from app.layout (the same headings, notes and controls as the Dash app)
#  - every callback in app.py is run once for each choice its controls offer (each season, each bowling
#    type, runs or wickets), with the dashboard's default minimum-balls settings
#  - every version of every chart and table goes into the page; plain HTML radio buttons and CSS show the
#    version that matches the choice, so the page needs no JavaScript of its own (the charts are drawn by
#    Plotly's own library, the same one the Dash app uses)
# The minimum-balls sliders need a running Python server, so they work in the Dash app (python app.py).

import hashlib
import html as h
import itertools
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import plotly.offline as po          # noqa: E402

import app as A                      # noqa: E402
import queries as q                  # noqa: E402
import theme as T                    # noqa: E402

OUT = ROOT / "_site"
SITE_URL = "https://adityapathak2004.github.io/csk-ipl-dashboard/"
DESCRIPTION = ("IPL 2024-2026 ball by ball: where Chennai Super Kings fall behind the rest of the league, "
               "and which players could close the gap at the auction.")
TAB_IDS = ["q1", "q1b", "q2", "q3", "q4", "q5"]
SEASONS = A.SEASONS


def default_min(key, season):
    all_seasons, one_season = A.MIN_DEFAULTS[key]
    return all_seasons if season == q.ALL_SEASONS else one_season


# Each tab: the callback, the controls it depends on (with their choices), and the order of its outputs.
TABS = {
    "q1": dict(fn=lambda c: A.update_q1(c["q1-season"]),
               controls={"q1-season": SEASONS},
               outputs=["q1-finding", "q1-bar", "q1-trend", "q1-table"]),
    "q1b": dict(fn=lambda c: A.update_q1b(c["q1b-season"], default_min("q1b", c["q1b-season"]), ["y"]),
                controls={"q1b-season": SEASONS},
                outputs=["q1b-summary", "q1b-bar", "q1b-csk", "q1b-scatter", "q1b-table"]),
    "q2": dict(fn=lambda c: A.update_q2(c["q2-season"], default_min("q2", c["q2-season"]), ["y"]),
               controls={"q2-season": SEASONS},
               outputs=["q2-finding", "q2-scatter", "q2-table"]),
    "q3": dict(fn=lambda c: A.update_q3(c["q3-season"], default_min("q3", c["q3-season"]), c["q3-type"]),
               controls={"q3-season": SEASONS, "q3-type": ["all", "pace", "spin"]},
               outputs=["q3-finding", "q3-scatter", "q3-table"]),
    "q4": dict(fn=lambda c: A.update_q4(c["q4-what"]),
               controls={"q4-what": ["runs", "wickets"]},
               outputs=["q4-finding", "q4-bar", "q4-names", "q4-with"]),
    "q5": dict(fn=lambda c: A.update_q5(c["q5-type"], c["q5-season"], default_min("q5", c["q5-season"]), ["y"]),
               controls={"q5-type": ["spin", "pace"], "q5-season": SEASONS},
               outputs=["q5-finding", "q5-chepauk", "q5-venues", "q5-table"]),
}


# ------------------------------------------------------------------ outputs: run every callback for every choice
def combos(controls):
    keys = list(controls)
    for values in itertools.product(*(controls[k] for k in keys)):
        yield dict(zip(keys, values))


def combo_key(controls, choice):
    return "|".join(str(choice[k]) for k in controls)


def build_outputs():
    """{output_id: {combo_key: html}}; an output that is the same for every choice keeps one entry"""
    out = {}
    for tab, spec in TABS.items():
        rendered = {oid: {} for oid in spec["outputs"]}
        for choice in combos(spec["controls"]):
            key = combo_key(spec["controls"], choice)
            for oid, value in zip(spec["outputs"], spec["fn"](choice)):
                rendered[oid][key] = render_output(value, f"{oid}|{key}")
        for oid, versions in rendered.items():
            # the same for every choice? keep one copy (compared without the chart IDs, which differ by place)
            plain = {re.sub(r"g[0-9a-f]{12}", "", v) for v in versions.values()}
            out[oid] = {"*": next(iter(versions.values()))} if len(plain) == 1 else versions
    return out


GRAPH_DIV = re.compile(r'id="([0-9a-f-]{36})"')


def figure_html(fig, salt):
    """the chart as a <div> plus Plotly's own drawing call (no JavaScript of ours)"""
    html_ = fig.to_html(full_html=False, include_plotlyjs=False, config=T.GRAPH_CONFIG)
    # Plotly names each chart with a random ID; name it after its place and content so rebuilds are repeatable
    stable = "g" + hashlib.sha1((salt + fig.to_json()).encode()).hexdigest()[:12]
    for old in set(GRAPH_DIV.findall(html_)):
        html_ = html_.replace(old, stable)
    return html_


def render_output(value, salt):
    if hasattr(value, "to_plotly_json") and type(value).__name__ == "Figure":
        return figure_html(value, salt)
    return render(value)


# ------------------------------------------------------------------ tables (the DataTable a callback returns)
def cell_text(value, col):
    if value is None or (isinstance(value, float) and value != value):
        return ""
    fmt = col.get("format")
    if fmt is not None:
        spec = fmt.to_plotly_json().get("specifier", "")
        found = re.fullmatch(r"\.(\d)f", spec)
        if found:
            return f"{float(value):.{found.group(1)}f}"
    if isinstance(value, float) and value.is_integer():
        return f"{int(value)}"
    return str(value)


def matches_rule(rule, row):
    """the few filter_query forms app.py uses: {col} = "X" and {col} < number"""
    m = re.fullmatch(r'\{(\w+)\} = "(.*)"', rule)
    if m:
        return str(row.get(m.group(1))) == m.group(2)
    m = re.fullmatch(r"\{(\w+)\} < (-?[\d.]+)", rule)
    if m:
        v = row.get(m.group(1))
        return v is not None and v == v and float(v) < float(m.group(2))
    raise ValueError(f"build.py does not understand the table rule {rule!r}")


def class_attr(classes):
    return ' class="' + " ".join(classes) + '"' if classes else ""


def render_table(dt):
    cols = dt.columns
    rules = dt.style_data_conditional or []
    head = "".join(f'<th scope="col" class="{"num" if c.get("type") == "numeric" else ""}">{esc(c["name"])}</th>'
                   for c in cols)
    body = []
    for row in dt.data:
        row_cls = []
        if row.get("team") == "CSK":
            row_cls.append("csk")
        for r in rules:
            if "column_id" not in r["if"] and r.get("color") == T.GREY and matches_rule(r["if"]["filter_query"], row):
                row_cls.append("muted")
        cells = []
        for c in cols:
            cls = ["num"] if c.get("type") == "numeric" else []
            if c["id"] == "team" and row.get("team") == "CSK":
                cls.append("strong")
            for r in rules:
                if r["if"].get("column_id") == c["id"] and r.get("color") == T.ORANGE_TEXT \
                        and matches_rule(r["if"]["filter_query"], row):
                    cls.append("neg")
            cells.append(f"<td{class_attr(cls)}>{esc(cell_text(row.get(c['id']), c))}</td>")
        body.append(f"<tr{class_attr(row_cls)}>{''.join(cells)}</tr>")
    if not body:
        body.append(f'<tr><td colspan="{len(cols)}" class="empty">No players pass these settings.</td></tr>')
    return (f'<div class="table-scroll"><table class="data-table"><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>')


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


def radios(name, opts, chosen):
    return "".join(f'<label><input type="radio" name="{esc(name)}" value="{esc(v)}"'
                   f'{" checked" if v == chosen else ""}> {esc(label)}</label>' for v, label in opts)


OUTPUTS = {}


def variants(oid, wrap, tag="div"):
    """every version of one output; CSS shows the one that matches the checked choices.
    Inside a paragraph the versions are <span>s, because a <p> cannot contain a <div>."""
    versions = OUTPUTS[oid]
    if "*" in versions:
        return wrap(versions["*"])
    return (f'<{tag} class="variants">' + "".join(f'<{tag} class="variant" data-v="{esc(k)}">{wrap(v)}</{tag}>'
                                                  for k, v in versions.items()) + f"</{tag}>")


def render(c):
    if c is None:
        return ""
    if isinstance(c, (list, tuple)):
        return "".join(render(x) for x in c)
    if isinstance(c, (str, int, float)):
        return esc(c)
    kind, ns = type(c).__name__, getattr(c, "_namespace", "")
    cid = getattr(c, "id", None)

    if ns == "dash_html_components":
        tag = kind.lower()
        if cid in OUTPUTS:              # a finding or a table the callbacks fill in
            inner = "span" if tag in ("p", "span", "strong", "em", "h1", "h2", "h3", "h4") else "div"
            return f"<{tag}{attrs(c)}>" + variants(cid, lambda x: x, inner) + f"</{tag}>"
        return f"<{tag}{attrs(c)}>{render(getattr(c, 'children', None))}</{tag}>"

    if kind == "DataTable":
        return render_table(c)
    if kind == "Graph":
        return variants(cid, lambda x: f'<div class="graph">{x}</div>')
    if kind == "Dropdown":         # season picker -> radio buttons
        return f'<div class="choices season" role="radiogroup" aria-label="Season">' \
               f'{radios(cid, options(c.options), c.value)}</div>'
    if kind == "RadioItems":
        return f'<div class="choices" role="radiogroup">{radios(cid, options(c.options), c.value)}</div>'
    if kind == "Slider":
        key = cid.rsplit("-", 1)[0]
        a, o = A.MIN_DEFAULTS[key]
        return (f'<p class="static-note">{a} for all three seasons, {o} for one season. '
                f'To change it, run the full dashboard on your computer (python app.py).</p>')
    if kind == "Checklist":
        label = options(c.options)[0][1]
        return f'<p class="static-note"><span aria-hidden="true">&#10003;</span> {esc(label)}</p>'
    if kind == "Tabs":
        inputs, labels, panels = [], [], []
        for i, (tab, tid) in enumerate(zip(c.children, TAB_IDS)):
            inputs.append(f'<input type="radio" class="tab-radio" name="tab" id="tab-{tid}"'
                          f'{" checked" if i == 0 else ""} aria-label="{esc(tab.label)}">')
            labels.append(f'<label for="tab-{tid}">{esc(tab.label)}</label>')
            panels.append(f'<div role="tabpanel" class="tab-panel" id="panel-{tid}">{render(tab.children)}</div>')
        return (f'<div class="static-tabs">{"".join(inputs)}<nav class="tabbar">{"".join(labels)}</nav>'
                f'<div class="tab-panels">{"".join(panels)}</div></div>')
    raise ValueError(f"build.py doesn't know how to draw a {kind}")


def choice_css():
    """one CSS rule per tab and per version: show the version whose choices are all checked"""
    rules = []
    for i, tid in enumerate(TAB_IDS):
        rules.append(f".static-tabs:has(#tab-{tid}:checked) #panel-{tid}"
                     "{position:static;height:auto;overflow:visible;visibility:visible}")
        rules.append(f".static-tabs:has(#tab-{tid}:checked) .tabbar label[for=tab-{tid}]"
                     "{color:var(--navy);font-weight:600;border-bottom-color:var(--yellow)}")
        rules.append(f".static-tabs:has(#tab-{tid}:checked) .tabbar label[for=tab-{tid}]::before"
                     "{background:var(--yellow);border-color:var(--yellow);color:var(--navy)}")
        rules.append(f".static-tabs:has(#tab-{tid}:focus-visible) .tabbar label[for=tab-{tid}]"
                     "{outline:2px solid var(--cerulean);outline-offset:-2px}")
    for tid, spec in TABS.items():
        for choice in combos(spec["controls"]):
            has = "".join(f':has(input[name="{k}"][value="{v}"]:checked)' for k, v in choice.items())
            rules.append(f'#panel-{tid}{has} .variant[data-v="{combo_key(spec["controls"], choice)}"]'
                         "{position:static;height:auto;overflow:visible;visibility:visible}")
    return "\n".join(rules)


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
<style>{choice_css}</style>
<script src="plotly.min.js?v={plotly_version}"></script>
</head>
<body class="static">
{body}
</body>
</html>
"""


def main():
    global OUTPUTS
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    OUTPUTS = build_outputs()
    body = render(A.app.layout)
    plotly_js = po.get_plotlyjs()                                           # same Plotly as the Dash app
    style = (ROOT / "assets" / "style.css").read_text(encoding="utf-8")
    # browsers cache GitHub Pages files for ~10 minutes; a fingerprint of the content in every link
    # makes them fetch the new files as soon as a build changes anything
    version = hashlib.sha1(style.encode()).hexdigest()[:10]
    plotly_version = hashlib.sha1(plotly_js.encode()).hexdigest()[:10]
    page = (PAGE.replace("{description}", esc(DESCRIPTION)).replace("{url}", SITE_URL)
            .replace("{version}", version).replace("{plotly_version}", plotly_version)
            .replace("{choice_css}", choice_css()).replace("{body}", body))
    (OUT / "index.html").write_text(page, encoding="utf-8")
    (OUT / "plotly.min.js").write_text(plotly_js, encoding="utf-8")
    (OUT / "style.css").write_text(style, encoding="utf-8")
    shutil.copytree(ROOT / "assets" / "fonts", OUT / "fonts")
    shutil.copy(ROOT / "assets" / "favicon.ico", OUT / "favicon.ico")
    shutil.copy(ROOT / "docs" / "screenshot.png", OUT / "og.png")   # picture shown when the link is shared
    (OUT / ".nojekyll").write_text("")
    for f in sorted(OUT.iterdir()):
        size = f.stat().st_size if f.is_file() else sum(x.stat().st_size for x in f.iterdir())
        print(f"{f.name:16s} {size / 1024:8.0f} KB")


if __name__ == "__main__":
    main()
