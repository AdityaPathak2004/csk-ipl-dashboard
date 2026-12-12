# look and feel shared by app.py (Dash) and static_site/build.py (GitHub Pages)
# colours are the CSK brand palette. Checked with a colour-blindness validator: yellow vs navy and
# orange vs cerulean stay distinct for every type of colour blindness. Brand yellow is very light on
# white, so yellow marks get a darker edge, CSK points always carry a name label, and every chart has
# a table under it.

import plotly.graph_objects as go
import plotly.io as pio

NAVY = "#1D418C"         # CSK navy: header band, headings, and "the rest of the league" in charts
YELLOW = "#F9CD05"       # CSK signature yellow: only ever CSK's own numbers (and the accents)
ORANGE = "#F15C19"       # CSK orange: CSK behind the league
CERULEAN = "#00ADEF"     # CSK cerulean: CSK ahead of the league
GREY = "#A9B2C3"         # neutral background points, e.g. the other grounds

INK = "#14284F"          # body text: a deeper shade of the navy
INK_2 = "#56637C"        # notes, axis labels
HAIRLINE = "#E2E7F0"     # gridlines, table rules
AXIS = "#C2CBDA"         # chart baseline
YELLOW_EDGE = "#C9A400"  # thin edge so yellow bars stand out on white
ORANGE_TEXT = "#B8400B"  # orange dark enough to read as text

PHASE_COLORS = {"Powerplay": NAVY, "Middle": ORANGE, "Death": CERULEAN}

FONT = '"IBM Plex Sans", "Helvetica Neue", Arial, sans-serif'
SERIF = '"Source Serif 4", Georgia, "Times New Roman", serif'

TEMPLATE = go.layout.Template(
    layout=dict(
        font=dict(family=FONT, size=13, color=INK),
        title=dict(font=dict(family=FONT, size=15, color=NAVY, weight=600), x=0, xanchor="left",
                   xref="container", pad=dict(l=14), y=0.985, yanchor="top", yref="container"),
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        colorway=[NAVY, ORANGE, CERULEAN, YELLOW],
        margin=dict(l=64, r=24, t=76, b=48),
        xaxis=dict(showgrid=False, linecolor=AXIS, ticks="", zeroline=False, automargin=True,
                   title=dict(font=dict(size=12, color=INK_2)), tickfont=dict(color=INK_2)),
        yaxis=dict(gridcolor=HAIRLINE, gridwidth=1, zeroline=False, linecolor=AXIS, ticks="", automargin=True,
                   title=dict(font=dict(size=12, color=INK_2)), tickfont=dict(color=INK_2)),
        # legend on the title row, right-hand side (a legend pinned to the figure's left edge makes
        # plotly reserve a wide left margin)
        legend=dict(orientation="h", x=1, xanchor="right", xref="paper", y=0.985, yanchor="top", yref="container",
                    title_text="",
                    font=dict(size=12, color=INK_2), bgcolor="rgba(0,0,0,0)"),
        hoverlabel=dict(bgcolor="#FFFFFF", bordercolor=AXIS, font=dict(family=FONT, size=12, color=INK)),
        bargap=0.5,
        bargroupgap=0.08,
        barcornerradius=4,
    ),
    data=dict(
        bar=[go.Bar(textfont=dict(color=INK, size=12), textposition="outside", cliponaxis=False)],
        scatter=[go.Scatter(marker=dict(line=dict(color="#FFFFFF", width=1.5)), cliponaxis=False)],
    ),
)
pio.templates["csk"] = TEMPLATE
pio.templates.default = "csk"

# plotly toolbar: keep download-as-PNG, drop the rest
GRAPH_CONFIG = {"displaylogo": False, "responsive": True,
                "modeBarButtonsToRemove": ["select2d", "lasso2d", "autoScale2d", "toggleSpikelines",
                                           "hoverClosestCartesian", "hoverCompareCartesian"]}

# column headings for the tables (anything not listed is shown as "Sentence case")
COLUMN_LABELS = {
    "phase_name": "Phase", "csk_bat_rr": "CSK run rate", "league_bat_rr": "League run rate",
    "bat_gap": "Batting gap", "csk_wkts_lost": "CSK wickets lost / inns",
    "league_wkts_lost": "League wickets lost / inns", "csk_bowl_econ": "CSK economy",
    "league_bowl_econ": "League economy", "bowl_gap": "Bowling gap",
    "batting_hand": "Bats", "strike_rate": "Strike rate", "balls_per_out": "Balls per out",
    "boundary_pct": "Boundary %", "dot_pct": "Dot %", "sr_vs_league": "SR vs league",
    "wkts": "Wickets", "wkts_per_4_overs": "Wickets per 4 overs", "balls_per_wkt": "Balls per wicket",
    "overall_rank": "Overall rank", "top1": "Top player", "top1_share": "Top player %",
    "top2": "Second player", "top2_share": "Top 2 %", "team_total": "Team total",
    "won_with": "Won with", "win_pct_with": "Win % with", "range_with": "Likely range with",
    "missed": "Missed", "won_without": "Won without", "win_pct_without": "Win % without",
    "range_without": "Likely range without",
}


def column_label(col):
    return COLUMN_LABELS.get(col, col.replace("_", " ").capitalize())


def finish(fig, legend_below=False):
    """last touches every chart gets: no legend title, values outside the bar ends,
    and the legend under the plot when facet titles need the space above it"""
    fig.update_layout(legend_title_text="")
    fig.update_traces(selector=dict(type="bar"), textposition="outside", cliponaxis=False,
                      textfont=dict(color=INK, size=12))
    for tr in fig.data:   # brand yellow is pale on white: give its marks an edge
        if getattr(tr.marker, "color", None) == YELLOW:
            tr.marker.line = dict(color=YELLOW_EDGE, width=1) if tr.type == "bar" else dict(color=NAVY, width=1.5)
    if legend_below:
        fig.update_layout(legend=dict(xref="paper", x=0, xanchor="left", yref="paper", y=-0.12, yanchor="top"),
                          margin=dict(b=72))
    return fig
