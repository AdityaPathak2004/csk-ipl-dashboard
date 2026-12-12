# Step 5 - Dash app for the CSK report
# run:  python app.py   then open http://127.0.0.1:8051

import functools
import math
import threading

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from dash import Dash, dcc, html, dash_table, Input, Output
from dash.dash_table.Format import Format, Scheme

import queries as q
import theme as T

SEASONS = ["2024", "2025", "2026", "2024-26"]
PHASES = ["Powerplay", "Middle", "Death"]

# default "minimum balls" for each tab's slider: (all 3 seasons, a single season).
# one season has about a third of the balls, so the bar drops to keep ~40-60 players in the list.
MIN_DEFAULTS = {
    "q1b": (q.MIN_BALLS_BAT, 30),    # balls faced vs spin in overs 7-15
    "q2": (q.MIN_BALLS_BAT, 25),     # balls faced in the death
    "q3": (q.MIN_BALLS_BOWL, 48),    # legal balls bowled in the powerplay
    "q5": (q.MIN_BALLS_BAT, 30),     # balls faced vs pace / spin
}
CSK_MIN_BALLS = 12      # CSK batters table on tab 1b: at least 2 overs faced
SMALL_SAMPLE = 5        # with/without table: fewer games than this is too few to judge

app = Dash(__name__, title="CSK auction report")
server = app.server

# Plotly Express isn't thread-safe, and Dash runs all the callbacks at the same time when the
# page loads. That crashed the death-overs chart now and then (blank chart + error 500), so the
# figure-building callbacks take turns. Each one takes well under half a second.
_figure_lock = threading.Lock()


def one_at_a_time(func):
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        with _figure_lock:
            return func(*args, **kwargs)
    return wrapper


# ------------------------------------------------------------------ small building blocks
def column_spec(df, col, numeric):
    """table column: nice heading, numbers right-aligned with a fixed number of decimals"""
    spec = {"name": T.column_label(col), "id": col, "type": "numeric" if col in numeric else "text"}
    if col in numeric:
        s = df[col].dropna().astype(float)
        if len(s) and ((s - s.round(0)).abs() > 1e-9).any():
            decimals = 2 if ((s - s.round(1)).abs() > 1e-9).any() else 1
            spec["format"] = Format(precision=decimals, scheme=Scheme.fixed)
    return spec


def table(df, page_size=10, extra_styles=None):
    numeric = set(df.select_dtypes("number").columns) - {"year"}
    right = [{"if": {"column_id": c}, "textAlign": "right"} for c in numeric]
    return html.Div(className="table-wrap", children=dash_table.DataTable(
        data=df.to_dict("records"),
        columns=[column_spec(df, c, numeric) for c in df.columns],
        page_size=page_size,
        sort_action="native",
        style_as_list_view=True,
        style_table={"overflowX": "auto"},
        style_cell={"fontFamily": T.FONT, "fontSize": 13, "color": T.INK, "padding": "8px 12px",
                    "textAlign": "left", "border": "none", "borderBottom": f"1px solid {T.HAIRLINE}",
                    "whiteSpace": "normal", "height": "auto", "minWidth": "60px"},
        style_cell_conditional=right,
        style_header={"backgroundColor": "#EEF2F9", "fontWeight": 600, "color": T.NAVY,
                      "border": "none", "borderBottom": f"1px solid {T.AXIS}"},
        style_header_conditional=right,
        style_data_conditional=[{"if": {"filter_query": '{team} = "CSK"'}, "backgroundColor": "#FFF6CC"},
                                {"if": {"filter_query": '{team} = "CSK"', "column_id": df.columns[0]},
                                 "boxShadow": f"inset 4px 0 0 {T.YELLOW}"},
                                {"if": {"filter_query": '{team} = "CSK"', "column_id": "team"}, "fontWeight": 600}]
                               + (extra_styles or []),
    ))


def lede(text, **kw):
    return html.P(text, className="lede", **kw)


def graph(id_):
    return html.Div(className="panel", children=dcc.Graph(id=id_, config=T.GRAPH_CONFIG))


def control(label, component, grow=False):
    return html.Div(className="control grow" if grow else "control",
                    children=[html.Span(label, className="control-label"), component])


def season_picker(id_):
    return control("Season", dcc.Dropdown(SEASONS, q.ALL_SEASONS, id=id_, clearable=False,
                                          style={"width": "150px"}))


def min_slider(key, label, lo, hi, step, marks):
    return control(label, dcc.Slider(lo, hi, step, value=MIN_DEFAULTS[key][0],
                                     marks={m: str(m) for m in marks}, id=f"{key}-min"), grow=True)


def only_good(id_, label="Only batters who get out less often than average"):
    return control("Filter", dcc.Checklist([{"label": f" {label}", "value": "y"}], ["y"], id=id_))


def league_lines(fig, x=None, y=None):
    """dashed league-average reference lines, named at the end"""
    style = dict(line_dash="dash", line_width=1.5, line_color=T.INK_2)
    if y is not None:
        fig.add_hline(y=y, annotation_text=f"League average {y:g}", annotation_position="top right",
                      annotation_font=dict(size=11, color=T.INK_2), **style)
    if x is not None:
        fig.add_vline(x=x, annotation_text=f"League average {x:g}", annotation_position="bottom right",
                      annotation_font=dict(size=11, color=T.INK_2), **style)


def tidy_facets(fig):
    """facet titles say '2024', not 'year=2024'"""
    fig.for_each_annotation(lambda a: a.update(text=a.text.split("=")[-1], font=dict(size=13, color=T.INK)))


def batter_scatter(df, y_label, title):
    """balls per dismissal vs strike rate, CSK in gold, top 10 + CSK names written on."""
    df = df.copy()
    df["balls_per_out"] = df.balls_per_out.fillna(df.balls)   # never out -> use balls faced
    df["who"] = df.team.where(df.team == "CSK", "Other teams")
    # only write names for the top 10 + CSK players, otherwise it's unreadable (hover shows the rest)
    df["label"] = df.batter.where((df.strike_rate.rank(ascending=False) <= 10) | (df.team == "CSK"), "")
    fig = px.scatter(df, x="balls_per_out", y="strike_rate", color="who", hover_name="batter",
                     hover_data={"team": True, "runs": True, "balls": True, "outs": True, "who": False,
                                 "label": False},
                     text="label", category_orders={"who": ["Other teams", "CSK"]},
                     color_discrete_map={"CSK": T.YELLOW, "Other teams": T.NAVY},
                     labels={"balls_per_out": "Balls per dismissal", "strike_rate": y_label},
                     title=title, height=560)
    T.finish(fig)
    fig.update_traces(textfont=dict(size=10, color=T.INK_2), marker_size=10)
    place_names(fig, df, "balls_per_out", "strike_rate")
    if len(df):
        league_lines(fig, x=df.league_balls_per_out.iloc[0], y=df.league_sr.iloc[0])
    return fig


def win_range(wins, games, z=1.96):
    """95% Wilson interval for a win % (works for small samples, unlike +/- 2 standard errors)."""
    if not games:
        return None
    p = wins / games
    d = 1 + z * z / games
    centre = (p + z * z / (2 * games)) / d
    half = z * math.sqrt(p * (1 - p) / games + z * z / (4 * games * games)) / d
    return 100 * max(0.0, centre - half), 100 * min(1.0, centre + half)


def fmt_range(r):
    return "" if r is None else f"{r[0]:.0f}-{r[1]:.0f}%"


def with_without_verdict(row):
    if row.missed == 0:
        return "never missed a game"
    if row.missed < SMALL_SAMPLE:
        return "too few games to judge"
    w, wo = win_range(row.won_with, row.played), win_range(row.won_without, row.missed)
    if w[0] > wo[1]:
        return "clearly better WITH him"
    if wo[0] > w[1]:
        return "clearly better WITHOUT him"
    return "no clear difference"


def with_without_table():
    ww = q.run(q.Q4_WITH_WITHOUT)
    ww["range_with"] = [fmt_range(win_range(w, n)) for w, n in zip(ww.won_with, ww.played)]
    ww["range_without"] = [fmt_range(win_range(w, n)) for w, n in zip(ww.won_without, ww.missed)]
    ww["verdict"] = ww.apply(with_without_verdict, axis=1)
    return ww[["player", "role", "played", "won_with", "win_pct_with", "range_with",
               "missed", "won_without", "win_pct_without", "range_without", "verdict"]]


PHASE_WORDS = {"Powerplay": "the powerplay", "Middle": "the middle overs", "Death": "the death overs"}


def signed(x, digits=2):
    """+0.62 / −0.77 with a real minus sign"""
    return f"{x:+.{digits}f}".replace("-", "\u2212")


def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def label_positions(xs, ys, labels, order, keep, reverse_x=False, width=1000, height=410):
    """where each name goes around its dot so that names don't overlap, in rough screen pixels for a
    chart about 1000 x 410. Names earlier in `order` pick first. A name with no free spot is dropped
    (None) unless keep[i] is true; it still shows on hover. static_site/app.js has the same function."""
    out = ["top center"] * len(xs)
    if not len(xs):
        return out
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    sx, sy = width / (((x1 - x0) or 1) * 1.1), height / (((y1 - y0) or 1) * 1.1)   # plotly pads the axes
    placed = []
    for i in order:
        if not labels[i]:
            continue
        px = (x1 - xs[i]) * sx if reverse_x else (xs[i] - x0) * sx
        py = (y1 - ys[i]) * sy
        w, h, g = 6.0 * len(labels[i]) + 4, 13, 7
        options = [("top center", (px - w / 2, py - g - h, px + w / 2, py - g)),
                   ("bottom center", (px - w / 2, py + g, px + w / 2, py + g + h)),
                   ("middle right", (px + g, py - h / 2, px + g + w, py + h / 2)),
                   ("middle left", (px - g - w, py - h / 2, px - g, py + h / 2)),
                   ("top right", (px + 2, py - g - h, px + 2 + w, py - g)),
                   ("top left", (px - 2 - w, py - g - h, px - 2, py - g)),
                   ("bottom right", (px + 2, py + g, px + 2 + w, py + g + h)),
                   ("bottom left", (px - 2 - w, py + g, px - 2, py + g + h))]
        free = [(k, b) for k, b in options
                if not any(b[0] < c[2] and c[0] < b[2] and b[1] < c[3] and c[1] < b[3] for c in placed)]
        if free:
            out[i] = free[0][0]
            placed.append(free[0][1])
        elif keep[i]:
            placed.append(options[0][1])
        else:
            out[i] = None
    return out


def place_names(fig, df, x, y, reverse_x=False):
    """apply label_positions to a px scatter coloured by df.who (CSK names pick first and always stay)"""
    df = df.reset_index(drop=True)
    csk = (df.team == "CSK").tolist()
    order = [i for i in df.index if csk[i]] + [i for i in df.index if not csk[i]]
    pos = label_positions(df[x].tolist(), df[y].tolist(), df.label.tolist(), order, csk, reverse_x)
    df["pos"] = [p or "top center" for p in pos]
    df["label"] = [lab if p else "" for lab, p in zip(df.label, pos)]
    for tr in fig.data:
        tr.textposition = df.loc[df.who == tr.name, "pos"].tolist()
        tr.text = df.loc[df.who == tr.name, "label"].tolist()


# ---------------------------------------------------------------- one-line findings at the top of each tab
# (static_site/app.js has the same sentences for the tabs whose sliders change them)
def q1_finding(one, season):
    worst = one.loc[one.bat_gap.idxmin()]
    best_bowl = one.loc[one.bowl_gap.idxmax()]
    ahead = int((one.bowl_gap > 0).sum())
    if worst.bat_gap >= 0:
        bat = f"{season}: CSK out-scored the rest of the league in every phase with the bat."
    else:
        bat = (f"{season}: CSK's batting trails the league most in {PHASE_WORDS[worst.phase_name]}, "
               f"{abs(worst.bat_gap):.2f} runs an over slower.")
    if ahead == 3:
        bowl = (f" With the ball they were ahead in every phase, most of all in "
                f"{PHASE_WORDS[best_bowl.phase_name]} ({signed(best_bowl.bowl_gap)}).")
    else:
        bowl = f" With the ball they were ahead of the league in {ahead} of 3 phases."
    return bat + bowl


def q1b_summary(t, season):
    sr = t.set_index(["batters", "bowler_type"]).strike_rate
    gap_spin = sr["CSK", "spin"] - sr["Rest of league", "spin"]
    gap_pace = sr["CSK", "pace"] - sr["Rest of league", "pace"]
    return (f"{season}: in overs 7–15 CSK batters scored {sr['CSK', 'spin']} runs per 100 balls against spin, "
            f"the rest of the league {sr['Rest of league', 'spin']} ({signed(gap_spin, 1)}). "
            f"Against pace the gap is {signed(gap_pace, 1)}.")


def top_target_sentence(best):
    """' Best option outside CSK: X (TEAM), strike rate 184.4.' from a list sorted by strike rate"""
    others = best[best.team != "CSK"]
    if others.empty:
        return ""
    t = others.iloc[0]
    return f" Best option outside CSK: {t.batter} ({t.team}), strike rate {t.strike_rate:.1f}."


def q2_finding(df, season):
    if df.empty:
        return "No batters pass these settings. Lower the minimum balls or untick the filter."
    t = df.iloc[0]
    bpo = "never dismissed" if pd.isna(t.balls_per_out) else f"{t.balls_per_out:.1f} balls per dismissal"
    text = (f"{season}: the fastest finisher on this list is {t.batter} ({t.team}), strike rate "
            f"{t.strike_rate:.1f} with {bpo}.")
    csk = df.reset_index(drop=True)
    csk = csk[csk.team == "CSK"]
    if csk.empty:
        return text + " No CSK batter makes this list."
    c = csk.iloc[0]
    return text + f" CSK's best is {c.batter}, {c.strike_rate:.1f}, {ordinal(int(c.name) + 1)} of {len(df)}."


def q3_finding(df, season):
    if df.empty:
        return "No bowlers pass these settings. Lower the minimum balls."
    t = df.iloc[0]
    text = (f"{season}: the top-ranked new-ball bowler is {t.bowler} ({t.team}), economy {t.economy:.2f} "
            f"with {int(t.wkts)} wickets in {t.overs:g} overs.")
    csk = df.reset_index(drop=True)
    csk = csk[csk.team == "CSK"]
    if csk.empty:
        return text + " No CSK bowler makes this list."
    c = csk.iloc[0]
    return text + f" CSK's best is {c.bowler}, {ordinal(int(c.name) + 1)} of {len(df)}."


def q4_finding(df, what):
    year = df.year.max()
    d = df[df.year == year]
    csk = d[d.team == "CSK"].set_index("phase_name").top2_share
    avg = d[d.team != "CSK"].groupby("phase_name").top2_share.mean()
    diff = (csk - avg).dropna()
    people = "batters" if what == "runs" else "bowlers"
    bigger = int((diff > 0).sum())
    count = lambda k: "all three phases" if k == 3 else f"{k} of 3 phases"
    share = (f"a bigger share of the team's {what} than the average team's top two in {count(bigger)}"
             if bigger >= 2 else
             f"a smaller share of the team's {what} than the average team's top two in {count(3 - bigger)}")
    p = diff.abs().idxmax()
    return (f"{year}: CSK's top two {people} supplied {share}. The biggest difference is in "
            f"{PHASE_WORDS[p]}: {csk[p]:.0f}% against {avg[p]:.0f}%.")


def q5_finding(ch, vs):
    sr = ch.set_index(["batters", "bowler_type"]).strike_rate
    pace_word = "faster" if sr["CSK batters", "pace"] > sr["Visiting batters", "pace"] else "slower"
    spin_word = "faster" if sr["CSK batters", "spin"] > sr["Visiting batters", "spin"] else "slower"
    ranked = vs.sort_values("run_rate").reset_index(drop=True)
    pos = int(ranked.index[ranked.venue.str.startswith("MA Chidambaram")][0]) + 1
    where = "the lowest" if pos == 1 else f"the {ordinal(pos)} lowest"
    return (f"At Chepauk, CSK batters score {pace_word} than visiting batters against pace "
            f"({sr['CSK batters', 'pace']} vs {sr['Visiting batters', 'pace']}) and {spin_word} against spin "
            f"({sr['CSK batters', 'spin']} vs {sr['Visiting batters', 'spin']}). It has {where} run rate of "
            f"the {len(ranked)} grounds, {ranked.loc[pos - 1, 'run_rate']:.2f} runs an over.")


def headline_summary():
    """the answer to the page title, worked out from the data (so it stays right if the data changes).
    Returns text with the key numbers in bold."""
    g = q.run(q.Q1_PHASE_GAPS)
    g = g[g.season == q.ALL_SEASONS]
    worst = g.loc[g.bat_gap.idxmin()]
    behind = int((g.bat_gap < 0).sum())
    ahead = int((g.bowl_gap > 0).sum())
    m = q.run(q.Q1B_MIDDLE_BY_TYPE).set_index(["batters", "bowler_type"]).strike_rate
    phases = "all three batting phases" if behind == 3 else f"{behind} of 3 batting phases"
    return [
        f"Across 2024–26 CSK scored more slowly than the rest of the league in {phases}, and the gap is "
        f"widest in {PHASE_WORDS[worst.phase_name]} (", html.Strong(f"{abs(worst.bat_gap):.2f} runs an over"),
        " behind). Spin is the problem there: in overs 7–15 CSK scored ",
        html.Strong(f"{m['CSK', 'spin']:.0f}"), " runs per 100 balls against spin, the rest of the league ",
        html.Strong(f"{m['Rest of league', 'spin']:.0f}"), ". With the ball CSK were ahead of the league in ",
        html.Strong("every phase" if ahead == 3 else f"{ahead} of 3 phases"), ".",
    ]


def innings_strip():
    """the header picture: CSK's batting gap in every over of an innings, 2024-26.
    Orange bars hang below the line where CSK scored slower than the rest of the league,
    cerulean bars rise above it where they scored faster. Plain HTML, so it needs no chart library."""
    overs = q.run(q.Q1_OVER_GAPS)
    overs["gap"] = (overs.csk_rr - overs.league_rr).round(2)
    gaps = q.run(q.Q1_PHASE_GAPS)
    phase_gap = gaps[gaps.season == q.ALL_SEASONS].set_index("phase_name").bat_gap
    # one scale for bars going up and down; the zero line sits where the tallest bars on each side fit
    box = 120                                             # px, matches .innings-bars in style.css
    up_max = max(0.25, overs.gap.clip(lower=0).max())
    down_max = max(0.25, -overs.gap.clip(upper=0).min())
    px_per_run = (box - 8) / (up_max + down_max)
    up_px = round(up_max * px_per_run) + 4
    behind = int((overs.gap < 0).sum())
    worst = overs.loc[overs.gap.idxmin()]

    def minus(x):
        return f"{x:+.2f}".replace("-", "\u2212")

    bars = []
    for o in overs.itertuples():
        bar = html.Div(className="bar", style={"height": f"{max(3, round(abs(o.gap) * px_per_run))}px"})
        bars.append(html.Div(
            className="over " + ("behind" if o.gap < 0 else "ahead"), style={"--i": o.over_no},
            title=f"Over {o.over_no}: CSK {o.csk_rr:.2f} runs per over, rest of the league {o.league_rr:.2f} "
                  f"({minus(o.gap)})",
            children=[html.Div(className="half up", children=bar if o.gap >= 0 else None),
                      html.Div(className="half down", children=bar if o.gap < 0 else None)]))
    return html.Figure(
        className="innings", role="img",
        **{"aria-label": f"CSK scored more slowly than the rest of the league in {behind} of the 20 overs in "
                         f"2024-26; the biggest gap is over {worst.over_no} ({minus(worst.gap)} runs)."},
        children=[
            html.Figcaption(className="innings-title", children=[
                html.Span("CSK batting, over by over", className="innings-name"),
                html.Span(f"Behind the league in {behind} of 20 overs, 2024–26", className="innings-sub"),
            ]),
            html.Div(className="innings-bars", style={"--up": f"{up_px}px"}, children=bars),
            html.Div(className="innings-overs",
                     children=[html.Span(str(o)) for o in overs.over_no]),
            html.Div(className="innings-phases", children=[
                html.Div(className=f"phase {cls}", children=[html.Span(name), html.Span(minus(phase_gap[name]))])
                for name, cls in [("Powerplay", "pp"), ("Middle", "mid"), ("Death", "death")]]),
            html.Div(className="innings-key", children=[
                html.Span([html.I(className="swatch behind"), "Slower than the league"]),
                html.Span([html.I(className="swatch ahead"), "Faster"]),
                html.Span(className="innings-note", children=[
                    "Runs per over, CSK minus the rest of the league.",
                    html.Span(" Hover an over for its numbers.", className="hover-hint")]),
            ]),
        ])


# ------------------------------------------------------------------ layout
def section(*children):
    return html.Div(className="section", children=list(children))


app.layout = html.Div(className="app", children=[
    html.Header(className="masthead", children=html.Div(className="masthead-inner", children=[
        html.Div(className="masthead-text", children=[
            html.P("Chennai Super Kings auction report", className="kicker"),
            html.H1("Where is CSK losing ground?"),
            html.P(headline_summary(), className="standfirst"),
            html.P("IPL 2024 to 2026, every ball bowled. Powerplay is overs 1–6, middle overs 7–15, "
                   "death overs 16–20.", className="scope"),
        ]),
        innings_strip(),
    ])),

    html.Main(className="page", children=dcc.Tabs(className="csk-tabs", parent_className="csk-tabs",
             colors={"border": T.HAIRLINE, "primary": T.YELLOW, "background": "#FFFFFF"}, children=[
        # ---------------- Q1
        dcc.Tab(label="Phase gaps", className="tab", selected_className="tab--selected", children=section(
            html.H2("In which phase does CSK fall furthest behind the rest of the league?"),
            lede("Each bar is CSK minus the rest of the league (every ball the other 9 teams faced or bowled, "
                 "added together), in runs per over. Above zero CSK did better than the league: "
                 "faster scoring with the bat, fewer runs given away with the ball."),
            html.Div(className="controls", children=[season_picker("q1-season")]),
            html.P(id="q1-finding", className="finding"),
            graph("q1-bar"),
            graph("q1-trend"),
            html.H3("The numbers behind the chart"),
            html.Div(id="q1-table"),
        )),

        # ---------------- Q1b (follow-up to Q1: the middle overs)
        dcc.Tab(label="Middle overs vs spin", className="tab", selected_className="tab--selected",
                children=section(
            html.H2("Middle overs: is it pace or spin that slows CSK down?"),
            lede("Tab 1 shows overs 7–15 are CSK's weakest batting phase. This tab splits those overs by the "
                 "type of bowler, then looks for batters around the league who score fast against spin there."),
            html.Div(className="controls", children=[season_picker("q1b-season")]),
            html.P(id="q1b-summary", className="finding"),
            graph("q1b-bar"),
            html.H3("Every CSK batter against spin in the middle overs"),
            lede(f"CSK batters who faced at least {CSK_MIN_BALLS} balls of spin in overs 7–15 that season. "
                 "SR vs league is their strike rate minus the rest of the league's (red: slower)."),
            html.Div(id="q1b-csk"),
            html.H3("Who could fix it? The league's best batters against spin in overs 7–15"),
            lede("Top right is what CSK needs: fast scoring against spin without getting out often. "
                 "CSK players are in gold."),
            html.Div(className="controls", children=[
                min_slider("q1b", "Minimum balls faced against spin in overs 7–15", 15, 200, 5,
                           [15, 30, 60, 100, 150, 200]),
                only_good("q1b-filter"),
            ]),
            graph("q1b-scatter"),
            html.Div(id="q1b-table"),
        )),

        # ---------------- Q2
        dcc.Tab(label="Death finishers", className="tab", selected_className="tab--selected", children=section(
            html.H2("Who scores fastest at the death without getting out a lot?"),
            lede("Each dot is a batter in overs 16–20. Top right is what we want: a high strike rate and many "
                 "balls between dismissals. The dashed lines are the league averages for that season."),
            html.Div(className="controls", children=[
                season_picker("q2-season"),
                min_slider("q2", "Minimum balls faced in the death", 10, 150, 5, [10, 25, 50, 75, 100, 125, 150]),
                only_good("q2-filter"),
            ]),
            html.P(id="q2-finding", className="finding"),
            graph("q2-scatter"),
            html.Div(id="q2-table"),
        )),

        # ---------------- Q3
        dcc.Tab(label="Powerplay bowlers", className="tab", selected_className="tab--selected", children=section(
            html.H2("Which new-ball bowlers keep it tight and still take wickets?"),
            lede("Powerplay only (overs 1–6). Overall rank is the average of the economy, dot-ball and "
                 "wickets-per-4-overs ranks among the bowlers shown (lower is better). Bubble size is wickets."),
            html.Div(className="controls", children=[
                season_picker("q3-season"),
                min_slider("q3", "Minimum legal balls in the powerplay (24 = 4 overs)", 24, 240, 6,
                           [24, 48, 72, 96, 120, 180, 240]),
                control("Bowling type", dcc.RadioItems(["all", "pace", "spin"], "all", id="q3-type", inline=True)),
            ]),
            html.P(id="q3-finding", className="finding"),
            graph("q3-scatter"),
            html.Div(id="q3-table"),
        )),

        # ---------------- Q4
        dcc.Tab(label="Dependence on stars", className="tab", selected_className="tab--selected",
                children=section(
            html.H2("How much does CSK lean on its top one or two players?"),
            lede("Share of the team's runs (or wickets) in each phase that came from its top 2 players that "
                 "season, compared with the average of the other 9 teams."),
            html.Div(className="controls", children=[
                control("Show", dcc.RadioItems([{"label": " Runs (batting)", "value": "runs"},
                                                {"label": " Wickets (bowling)", "value": "wickets"}],
                                               "runs", id="q4-what", inline=True)),
            ]),
            html.P(id="q4-finding", className="finding"),
            graph("q4-bar"),
            html.H3("CSK's top two in each phase"),
            html.Div(id="q4-names"),
            html.H3("CSK's win % with and without each key player"),
            lede("Only counts seasons the player actually played for CSK, and leaves out washouts. The likely "
                 "range is where the true win % probably sits (95% Wilson interval): the fewer the games, the "
                 "wider it gets. No clear difference means the two ranges overlap. Grey rows: fewer than "
                 f"{SMALL_SAMPLE} games without the player, so the without numbers mean very little."),
            html.Div(id="q4-with"),
        )),

        # ---------------- Q5
        dcc.Tab(label="Chepauk and spin", className="tab", selected_className="tab--selected",
                children=section(
            html.H2("How do CSK batters handle pace and spin at Chepauk?"),
            lede("Chepauk (MA Chidambaram Stadium, Chennai) is CSK's home ground. All figures are 2024–26."),
            html.P(id="q5-finding", className="finding"),
            graph("q5-chepauk"),
            graph("q5-venues"),
            html.H3("The league's best batters against one type of bowling"),
            html.Div(className="controls", children=[
                control("Bowling type", dcc.RadioItems(["spin", "pace"], "spin", id="q5-type", inline=True)),
                season_picker("q5-season"),
                min_slider("q5", "Minimum balls faced against that type", 20, 300, 10,
                           [20, 60, 100, 150, 200, 250, 300]),
                only_good("q5-filter"),
            ]),
            html.Div(id="q5-table"),
        )),
    ])),

    html.Footer(className="footer", children=html.Div(className="footer-inner", children=[
        html.Div(className="footer-col", children=[
            html.P("About the data", className="footer-head"),
            html.P("Cricsheet ball-by-ball records, and CricketData.org for matches, squads and player styles. "
                   "Team is the last team a player played for in 2024–26. Outs count every dismissal except "
                   "retired hurt."),
        ]),
        html.Div(className="footer-col", children=[
            html.P("About this report", className="footer-head"),
            html.P("By Aditya Pathak, Nikhil Nagardona and Naga Rakesh Chowdary Nallamothu, for EAS 503 at the "
                   "University at Buffalo. Built with Python, SQLite, Dash and Plotly."),
            html.P(html.A("Source code on GitHub", href="https://github.com/AdityaPathak2004/csk-ipl-dashboard")),
        ]),
    ])),
])


# ------------------------------------------------------------------ callbacks
# picking a season resets that tab's "minimum balls" slider to a sensible default for it
def default_min_for(key):
    def set_default(season):
        all_seasons, one_season = MIN_DEFAULTS[key]
        return all_seasons if season == q.ALL_SEASONS else one_season
    return set_default


for _key in MIN_DEFAULTS:
    app.callback(Output(f"{_key}-min", "value"), Input(f"{_key}-season", "value"))(default_min_for(_key))


@app.callback(Output("q1-finding", "children"), Output("q1-bar", "figure"), Output("q1-trend", "figure"),
              Output("q1-table", "children"), Input("q1-season", "value"))
@one_at_a_time
def update_q1(season):
    df = q.run(q.Q1_PHASE_GAPS)
    one = df[df.season == season]
    long = pd.concat([
        one[["phase_name", "bat_gap"]].rename(columns={"bat_gap": "gap"}).assign(side="Batting"),
        one[["phase_name", "bowl_gap"]].rename(columns={"bowl_gap": "gap"}).assign(side="Bowling"),
    ])
    long["result"] = long.gap.map(lambda g: "CSK behind the league" if g < 0 else "CSK ahead of the league")
    bar = px.bar(long, x="phase_name", y="gap", color="result", facet_col="side", text="gap",
                 color_discrete_map={"CSK behind the league": T.ORANGE, "CSK ahead of the league": T.CERULEAN},
                 category_orders={"phase_name": PHASES, "side": ["Batting", "Bowling"],
                                  "result": ["CSK behind the league", "CSK ahead of the league"]},
                 labels={"phase_name": "", "gap": "Runs per over vs the league"},
                 title=f"CSK compared with the rest of the league, {season}", height=440)
    T.finish(bar)
    bar.update_traces(texttemplate="%{y:+.2f}")
    bar.add_hline(y=0, line_color=T.AXIS, line_width=1)
    tidy_facets(bar)

    per = df[df.season != q.ALL_SEASONS]
    trend = go.Figure()
    for ph in PHASES:
        d = per[per.phase_name == ph]
        years = [int(y) for y in d.season]   # numbers, not text: plotly.js 4 mis-draws a text axis with labels on it
        trend.add_scatter(x=years, y=d.bat_gap.tolist(), name=ph, mode="lines+markers",
                          line=dict(color=T.PHASE_COLORS[ph], width=2), marker=dict(size=8),
                          hovertemplate=f"{ph}, %{{x}}: %{{y:+.2f}} runs per over<extra></extra>")
        trend.add_annotation(x=years[-1], y=float(d.bat_gap.iloc[-1]), text=ph, showarrow=False,
                             xanchor="left", xshift=12, font=dict(size=12, color=T.INK_2))
    trend.add_hline(y=0, line_dash="dash", line_width=1.5, line_color=T.INK_2,
                    annotation_text="League level", annotation_position="top left",
                    annotation_font=dict(size=11, color=T.INK_2))
    trend.update_layout(title="CSK batting gap by season: is it getting better?", showlegend=False, height=400,
                        margin=dict(r=110, t=72),
                        xaxis=dict(title="", tickvals=[2024, 2025, 2026], ticktext=["2024", "2025", "2026"],
                                   range=[2023.85, 2026.15]),
                        yaxis=dict(title="Runs per over vs the league"))

    cols = ["phase_name", "csk_bat_rr", "league_bat_rr", "bat_gap", "csk_wkts_lost", "league_wkts_lost",
            "csk_bowl_econ", "league_bowl_econ", "bowl_gap"]
    return q1_finding(one, season), bar, trend, table(one[cols])


@app.callback(Output("q1b-summary", "children"), Output("q1b-bar", "figure"), Output("q1b-csk", "children"),
              Output("q1b-scatter", "figure"), Output("q1b-table", "children"),
              Input("q1b-season", "value"), Input("q1b-min", "value"), Input("q1b-filter", "value"))
@one_at_a_time
def update_q1b(season, min_balls, good_only):
    t = q.run(q.Q1B_MIDDLE_BY_TYPE, season=season)
    summary = q1b_summary(t, season)
    bar = px.bar(t, x="bowler_type", y="strike_rate", color="batters", barmode="group", text="strike_rate",
                 hover_data=["balls", "runs", "outs", "balls_per_out", "dot_pct", "boundary_pct"],
                 color_discrete_map={"CSK": T.YELLOW, "Rest of league": T.NAVY},
                 category_orders={"bowler_type": ["pace", "spin"], "batters": ["CSK", "Rest of league"]},
                 labels={"bowler_type": "", "strike_rate": "Strike rate in overs 7–15", "batters": ""},
                 title=f"Middle-overs strike rate against pace and spin, {season}", height=420)
    T.finish(bar).update_layout(bargap=0.62)
    bar.update_xaxes(ticktext=["Against pace", "Against spin"], tickvals=["pace", "spin"])

    csk = q.run(q.Q1B_CSK_VS_SPIN, season=season, min_balls=CSK_MIN_BALLS)
    csk_table = table(csk, 12, extra_styles=[
        {"if": {"filter_query": "{sr_vs_league} < 0", "column_id": "sr_vs_league"}, "color": T.ORANGE_TEXT,
         "fontWeight": 600}])

    best = q.run(q.Q5_BEST_VS_TYPE, bowl_type="spin", phase="Middle", season=season, min_balls=min_balls)
    if good_only:
        best = best[best.gets_out_less == 1]
    summary += top_target_sentence(best)
    fig = batter_scatter(best, "Strike rate against spin, overs 7–15",
                         f"Batters against spin in the middle overs, {season}")
    cols = ["batter", "team", "batting_hand", "balls", "runs", "outs", "strike_rate", "balls_per_out",
            "dot_pct", "boundary_pct"]
    return summary, bar, csk_table, fig, table(best[cols], 15)


@app.callback(Output("q2-finding", "children"), Output("q2-scatter", "figure"), Output("q2-table", "children"),
              Input("q2-season", "value"), Input("q2-min", "value"), Input("q2-filter", "value"))
@one_at_a_time
def update_q2(season, min_balls, good_only):
    df = q.run(q.Q2_DEATH_BATTERS, season=season, min_balls=min_balls)
    if good_only:
        df = df[df.gets_out_less == 1]
    fig = batter_scatter(df, "Strike rate in overs 16–20", f"Death-overs batters, {season}")
    cols = ["batter", "team", "batting_hand", "runs", "balls", "outs", "strike_rate", "balls_per_out",
            "boundary_pct", "dot_pct"]
    return q2_finding(df, season), fig, table(df[cols], 15)


@app.callback(Output("q3-finding", "children"), Output("q3-scatter", "figure"), Output("q3-table", "children"),
              Input("q3-season", "value"), Input("q3-min", "value"), Input("q3-type", "value"))
@one_at_a_time
def update_q3(season, min_balls, btype):
    df = q.run(q.Q3_POWERPLAY_BOWLERS, season=season, min_balls=min_balls)
    if btype != "all":
        df = df[df.pace_or_spin == btype]
    df["who"] = df.team.where(df.team == "CSK", "Other teams")
    df["label"] = df.bowler.where((df.overall_rank.rank() <= 10) | (df.team == "CSK"), "")
    fig = px.scatter(df, x="economy", y="dot_pct", size="wkts", color="who", hover_name="bowler",
                     hover_data={"team": True, "style": True, "overs": True, "wkts": True, "overall_rank": True,
                                 "who": False, "label": False},
                     text="label", size_max=24, category_orders={"who": ["Other teams", "CSK"]},
                     color_discrete_map={"CSK": T.YELLOW, "Other teams": T.NAVY},
                     labels={"economy": "Economy, runs per over (better to the right)", "dot_pct": "Dot ball %",
                             "wkts": "Wickets"},
                     title=f"Powerplay bowlers, {season}", height=560)
    T.finish(fig)
    fig.update_traces(textfont=dict(size=10, color=T.INK_2), marker_sizemin=4)
    place_names(fig, df, "economy", "dot_pct", reverse_x=True)
    fig.update_xaxes(autorange="reversed")   # so better bowlers are top right
    cols = ["bowler", "team", "style", "overs", "wkts", "economy", "dot_pct", "wkts_per_4_overs",
            "balls_per_wkt", "overall_rank"]
    return q3_finding(df, season), fig, table(df[cols], 15)


@app.callback(Output("q4-finding", "children"), Output("q4-bar", "figure"), Output("q4-names", "children"),
              Output("q4-with", "children"), Input("q4-what", "value"))
@one_at_a_time
def update_q4(what):
    df = q.run(q.Q4_DEPENDENCE)
    df = df[df.what == what].copy()
    df["who"] = df.team.where(df.team == "CSK", "Other 9 teams (average)")
    avg = df.groupby(["year", "phase_id", "phase_name", "who"], as_index=False).top2_share.mean().round(1)
    fig = px.bar(avg, x="phase_name", y="top2_share", color="who", barmode="group", facet_col="year",
                 text="top2_share", color_discrete_map={"CSK": T.YELLOW, "Other 9 teams (average)": T.NAVY},
                 labels={"top2_share": f"% of team {what} from its top 2 players", "phase_name": ""},
                 category_orders={"phase_name": PHASES, "who": ["CSK", "Other 9 teams (average)"]},
                 title=f"Share of the team's {what} that came from its top 2 players", height=440)
    T.finish(fig)
    fig.update_traces(selector=dict(name="Other 9 teams (average)"), textposition="none")
    tidy_facets(fig)
    names = df[df.team == "CSK"][["year", "phase_name", "top1", "top1_share", "top2", "top2_share", "team_total"]]
    grey = [{"if": {"filter_query": f"{{missed}} < {SMALL_SAMPLE}"}, "color": T.GREY}]
    return q4_finding(df, what), fig, table(names, 9), table(with_without_table(), 20, extra_styles=grey)


@app.callback(Output("q5-finding", "children"), Output("q5-chepauk", "figure"), Output("q5-venues", "figure"),
              Output("q5-table", "children"),
              Input("q5-type", "value"), Input("q5-season", "value"), Input("q5-min", "value"),
              Input("q5-filter", "value"))
@one_at_a_time
def update_q5(btype, season, min_balls, good_only):
    ch = q.run(q.Q5_CHEPAUK)
    f1 = px.bar(ch, x="bowler_type", y="strike_rate", color="batters", barmode="group", text="strike_rate",
                hover_data=["balls", "runs", "outs", "balls_per_out", "dot_pct"],
                color_discrete_map={"CSK batters": T.YELLOW, "Visiting batters": T.NAVY},
                category_orders={"batters": ["CSK batters", "Visiting batters"]},
                labels={"bowler_type": "", "strike_rate": "Strike rate at Chepauk", "batters": ""},
                title="Strike rate at Chepauk: CSK batters vs visiting batters", height=420)
    T.finish(f1).update_layout(bargap=0.62)
    f1.update_xaxes(ticktext=["Against pace", "Against spin"], tickvals=["pace", "spin"])

    vs = q.run(q.Q5_VENUE_SPIN)
    vs["ground"] = vs.city
    vs["chepauk"] = vs.venue.str.startswith("MA Chidambaram").map({True: "Chepauk", False: "Other grounds"})
    # dots, not bars: bars starting at 0 made every ground look the same, and bars that don't start
    # at 0 exaggerate the gaps. Dots on a zoomed axis show the differences honestly.
    vs = vs.sort_values("run_rate", ascending=False)   # hardest ground ends up at the top
    f2 = px.scatter(vs, x="run_rate", y="ground", color="chepauk", text="run_rate",
                    hover_data=["venue", "matches", "spin_overs_pct", "sr_vs_spin", "sr_vs_pace"],
                    color_discrete_map={"Chepauk": T.YELLOW, "Other grounds": T.GREY},
                    category_orders={"chepauk": ["Other grounds", "Chepauk"]},
                    labels={"run_rate": "Runs per over (all innings)", "ground": "", "chepauk": ""},
                    title="Run rate at each ground: Chepauk is the hardest place to score", height=480)
    T.finish(f2)
    f2.update_traces(marker_size=13, textposition="middle right", textfont=dict(size=11, color=T.INK_2))
    f2.update_yaxes(categoryorder="array", categoryarray=list(vs.ground), showgrid=False)
    f2.update_xaxes(showgrid=True, gridcolor=T.HAIRLINE, range=[vs.run_rate.min() - 0.3, vs.run_rate.max() + 0.4])

    best = q.run(q.Q5_BEST_VS_TYPE, bowl_type=btype, season=season, min_balls=min_balls)
    if good_only:
        best = best[best.gets_out_less == 1]   # never-dismissed batters stay in (they count as getting out less)
    cols = ["batter", "team", "batting_hand", "balls", "runs", "outs", "strike_rate", "average", "dot_pct"]
    return q5_finding(ch, q.run(q.Q5_VENUE_SPIN)), f1, f2, table(best[cols], 15)


if __name__ == "__main__":
    # 8050 is taken by my news app so using 8051.
    # debug keeps auto-reload on save; dev_tools_ui=False hides Dash's debug bar so the page stays clean
    # (errors still print in the terminal)
    app.run(debug=True, port=8051, dev_tools_ui=False)
