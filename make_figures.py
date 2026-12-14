# The visualizations behind the five findings, drawn with matplotlib from the project's own SQL queries.
#
#   python make_figures.py
#
# Writes figures/<name>.png (for slides and the article) and figures/<name>.pdf (for the report):
#   fig0_over_by_over          CSK's batting gap to the league in each of the 20 overs
#   fig1_phase_gaps            Q1  batting and bowling gap to the league in each phase
#   fig1b_middle_overs_spin    Q1  the middle-overs gap is against spin, and who scores fast against spin
#   fig2_death_finishers       Q2  the fastest death-over finishers who don't get out often
#   fig3_powerplay_bowlers     Q3  powerplay bowlers: economy, dot balls and wickets
#   fig4_wicket_dependence     Q4  share of wickets taken by each team's top two bowlers
#   fig5_chepauk               Q5  Chepauk is the slowest ground, and CSK bat no better there against spin
# Colours follow the dashboard: yellow = CSK, navy = the rest of the league,
# orange = CSK behind the league, cerulean = CSK ahead.

import math
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt                     # noqa: E402
import pandas as pd                                 # noqa: E402
from matplotlib import font_manager                 # noqa: E402
from matplotlib.text import Text                     # noqa: E402

import app as A                                     # noqa: E402
import queries as q                                 # noqa: E402
import theme as T                                   # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.environ.get("FIG_OUT", os.path.join(HERE, "figures"))
TITLES = os.environ.get("FIG_TITLES", "1") == "1"      # FIG_TITLES=0: no title inside the figure (for slides)
FONTS = os.path.join(HERE, "assets", "fonts")

for name in os.listdir(FONTS):                      # the dashboard's typeface, so the figures match it
    if name.endswith(".ttf"):
        font_manager.fontManager.addfont(os.path.join(FONTS, name))

INK, INK2, GRID, AXIS = T.INK, T.INK_2, T.HAIRLINE, T.AXIS
plt.rcParams.update({
    "font.family": "IBM Plex Sans", "font.size": 11, "axes.titlesize": 13, "axes.labelsize": 11,
    "xtick.labelsize": 10, "ytick.labelsize": 10, "legend.fontsize": 10, "axes.edgecolor": AXIS,
    "axes.linewidth": 0.8, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "axes.spines.top": False, "axes.spines.right": False, "grid.color": GRID, "grid.linewidth": 0.8,
    "axes.axisbelow": True, "text.color": INK, "figure.dpi": 100, "savefig.dpi": 220,
    "savefig.bbox": "tight", "savefig.pad_inches": 0.12, "pdf.fonttype": 42,
})
W, H = 10, 5.2          # inches; the same shape works full-width in the report and on a 16:9 slide


def title(fig, text, sub=None):
    if not TITLES:
        return
    fig.text(0.0, 1.0, text, ha="left", va="bottom", fontsize=15, fontweight=600, color=T.NAVY,
             transform=fig.transFigure)
    if sub:
        fig.text(0.0, 0.985, sub, ha="left", va="top", fontsize=11, color=INK2, transform=fig.transFigure)


def save(fig, name):
    os.makedirs(OUT, exist_ok=True)
    for ext in ("png", "pdf"):
        fig.savefig(os.path.join(OUT, f"{name}.{ext}"))
    plt.close(fig)


def bar_labels(ax, bars, values, fmt="{:+.2f}", inside=False, color=INK):
    for b, v in zip(bars, values):
        x = b.get_x() + b.get_width() / 2
        ax.annotate(fmt.format(v).replace("-", "−"), (x, v),
                    xytext=(0, 4 if v >= 0 else -4), textcoords="offset points", ha="center",
                    va="bottom" if v >= 0 else "top", fontsize=10.5, color=color, fontweight=600)


def place_labels(ax, xs, ys, labels, sizes=None, fontsize=9.5, color=INK, avoid=()):
    """name each point without covering other names or dots, or leaving the axes.
    sizes are the scatter marker areas (points^2), so big dots are kept clear too. Each name first tries 8 spots
    right next to its dot, then spots further out joined to the dot by a thin leader line.
    Call it after the title, legend and margins are final: names are placed in pixels, so a later layout change
    would move the dots under them. avoid: artists (such as the legend) that names must not cover."""
    fig = ax.figure
    fig.canvas.draw()
    r = fig.canvas.get_renderer()
    box = ax.get_window_extent(r)
    px_per_pt = fig.dpi / 72
    pts = ax.transData.transform(list(zip(xs, ys)))
    if sizes is None:
        sizes = [36] * len(xs)
    radii = [(s ** 0.5) / 2 * px_per_pt for s in sizes]       # dot radius in pixels
    pad = 2.5 * px_per_pt
    dirs = []                                                        # 16 directions, the 8 main ones first
    for k in [0, 4, 8, 12, 2, 6, 10, 14, 1, 3, 5, 7, 9, 11, 13, 15]:
        ang = math.radians(90 - k * 22.5)
        dx, dy = math.cos(ang), math.sin(ang)
        dirs.append(((dx, dy), "left" if dx > 0.3 else "right" if dx < -0.3 else "center",
                     "bottom" if dy > 0.3 else "top" if dy < -0.3 else "center"))
    taken = [a.get_window_extent(r) for a in avoid]

    def covers_dot(bb, i):
        for j, ((px, py), rad) in enumerate(zip(pts, radii)):
            if j == i:
                continue
            cx, cy = min(max(px, bb.x0), bb.x1), min(max(py, bb.y0), bb.y1)   # nearest point of the box
            if (cx - px) ** 2 + (cy - py) ** 2 < (rad + pad) ** 2:
                return True
        return False

    def gap(bb, j):                                                  # pixels from a box to dot j's edge
        px, py = pts[j]
        cx, cy = min(max(px, bb.x0), bb.x1), min(max(py, bb.y0), bb.y1)
        return ((cx - px) ** 2 + (cy - py) ** 2) ** 0.5 - radii[j]

    def ambiguous(bb, i):                                            # another dot sits about as close as its own
        mine = gap(bb, i)
        return any(gap(bb, j) < mine + 6 * px_per_pt for j in range(len(pts)) if j != i)

    def inside(bb):
        return box.x0 <= bb.x0 and bb.x1 <= box.x1 and box.y0 <= bb.y0 and bb.y1 <= box.y1

    for i, (x, y, lab) in enumerate(zip(xs, ys, labels)):
        if not lab:
            continue
        own = radii[i] / px_per_pt + 2                               # points from the dot's centre to its edge
        spots = [((dx * own, dy * own), ha, va, False) for (dx, dy), ha, va in dirs]
        for reach in (14, 24, 36, 50, 70, 95):
            spots += [((dx * (own + reach), dy * (own + reach)), ha, va, True) for (dx, dy), ha, va in dirs]
        placed = None
        for strict in (True, False):                                 # second pass: may sit on a dot, never a name
            for (dx, dy), ha, va, lead in spots:
                line = dict(arrowstyle="-", color=INK2, alpha=0.55, linewidth=0.8, shrinkA=1, shrinkB=radii[i] / px_per_pt + 1) \
                    if lead else None
                a = ax.annotate(lab, (x, y), xytext=(dx, dy), textcoords="offset points", ha=ha, va=va,
                                fontsize=fontsize, color=color, arrowprops=line, zorder=6)
                a.update_positions(r)
                bb = Text.get_window_extent(a, r).expanded(1.04, 1.12)        # the words only, not the leader line
                if inside(bb) and not any(bb.overlaps(t) for t in taken) and not (strict and covers_dot(bb, i)) \
                        and not (strict and not lead and ambiguous(bb, i)):
                    placed = bb
                    break
                a.remove()
            if placed is not None:
                taken.append(placed)
                break


# ------------------------------------------------------------------------------------------------ figures
def fig0_over_by_over():
    ov = q.run(q.Q1_OVER_GAPS)
    ov["gap"] = ov.csk_rr - ov.league_rr
    behind = int((ov.gap < 0).sum())
    fig, ax = plt.subplots(figsize=(W, 4.2))
    colors = [T.ORANGE if g < 0 else T.CERULEAN for g in ov.gap]
    ax.bar(ov.over_no, ov.gap, width=0.72, color=colors, edgecolor="white", linewidth=1)
    ax.axhline(0, color=INK, linewidth=0.9)
    for edge in (6.5, 15.5):
        ax.axvline(edge, color=AXIS, linewidth=1, linestyle=(0, (3, 3)))
    top = ov.gap.max() + 0.5
    for x0, lab in [(3.5, "Powerplay (overs 1–6)"), (11, "Middle overs (7–15)"), (18, "Death (16–20)")]:
        ax.text(x0, top, lab, ha="center", va="bottom", fontsize=10.5, color=INK2)
    worst = ov.loc[ov.gap.idxmin()]
    ax.annotate(f"Over {int(worst.over_no)}: {worst.gap:+.2f}".replace("-", "−"), (worst.over_no, worst.gap),
                xytext=(14, -2), textcoords="offset points", fontsize=10.5, color=T.ORANGE_TEXT, fontweight=600,
                va="center")
    ax.set_xticks(range(1, 21))
    ax.set_xlim(0.4, 20.6)
    ax.set_ylim(ov.gap.min() - 0.35, top + 0.45)
    ax.set_xlabel("Over")
    ax.set_ylabel("Runs per over, CSK minus league")
    ax.yaxis.grid(True)
    title(fig, f"CSK scored more slowly than the league in {behind} of the 20 overs",
          "Batting run rate, CSK minus the other nine teams, IPL 2024–26")
    fig.subplots_adjust(top=0.86)
    save(fig, "fig0_over_by_over")


def fig1_phase_gaps():
    g = q.run(q.Q1_PHASE_GAPS)
    g = g[g.season == q.ALL_SEASONS].set_index("phase_name").loc[["Powerplay", "Middle", "Death"]]
    fig, axes = plt.subplots(1, 2, figsize=(W, H), sharey=True)
    lim = max(g.bat_gap.abs().max(), g.bowl_gap.abs().max()) + 0.25
    for ax, col, head in [(axes[0], "bat_gap", "Batting: CSK scoring rate minus league"),
                          (axes[1], "bowl_gap", "Bowling: league scoring rate minus CSK")]:
        vals = g[col].tolist()
        bars = ax.bar(range(3), vals, width=0.58, color=[T.ORANGE if v < 0 else T.CERULEAN for v in vals],
                      edgecolor="white", linewidth=1)
        bar_labels(ax, bars, vals)
        ax.axhline(0, color=INK, linewidth=0.9)
        ax.set_xticks(range(3), ["Powerplay\novers 1–6", "Middle\novers 7–15", "Death\novers 16–20"])
        ax.set_ylim(-lim, lim)
        ax.set_title(head, loc="left", fontsize=11.5, color=INK, fontweight=500, pad=10)
        ax.yaxis.grid(True)
        ax.tick_params(axis="x", length=0)
    axes[0].set_ylabel("Runs per over (above zero = better than league)")
    title(fig, "CSK's batting trails the league in every phase; its bowling leads in every phase",
          "Runs per over versus the other nine teams, IPL 2024–26 (orange = CSK behind, blue = CSK ahead)")
    fig.subplots_adjust(top=0.82, wspace=0.08)
    save(fig, "fig1_phase_gaps")


def fig1b_middle_overs_spin():
    m = q.run(q.Q1B_MIDDLE_BY_TYPE).set_index(["batters", "bowler_type"]).strike_rate
    best = q.run(q.Q5_BEST_VS_TYPE, bowl_type="spin", phase="Middle", min_balls=60)
    best = best[best.gets_out_less == 1]
    fig, (ax, ax2) = plt.subplots(1, 2, figsize=(W, H), gridspec_kw={"width_ratios": [0.8, 1.2]})
    w = 0.36
    for i, bt in enumerate(["pace", "spin"]):
        c, r = m[("CSK", bt)], m[("Rest of league", bt)]
        b1 = ax.bar(i - w / 2 - 0.01, c, w, color=T.YELLOW, edgecolor=T.YELLOW_EDGE, linewidth=1,
                    label="CSK" if i == 0 else None)
        b2 = ax.bar(i + w / 2 + 0.01, r, w, color=T.NAVY, edgecolor="white", linewidth=1,
                    label="Rest of league" if i == 0 else None)
        for b, v in ((b1, c), (b2, r)):
            ax.text(b[0].get_x() + b[0].get_width() / 2, v + 2, f"{v:.1f}", ha="center", va="bottom",
                    fontsize=10.5, fontweight=600)
        ax.text(i, max(c, r) + 17, f"gap {c - r:+.1f}".replace("-", "−"), ha="center", va="bottom",
                fontsize=10.5, color=T.ORANGE_TEXT if c < r else T.NAVY, fontweight=600)
    ax.set_xticks([0, 1], ["Against pace", "Against spin"])
    ax.set_ylim(0, 195)
    ax.set_ylabel("Strike rate (runs per 100 balls), overs 7–15")
    ax.yaxis.grid(True)
    ax.tick_params(axis="x", length=0)
    ax.legend(frameon=False, loc="upper left", ncol=2, bbox_to_anchor=(0, 1.02))
    ax.set_title("CSK versus the league, middle overs", loc="left", fontsize=11.5, fontweight=500, pad=10)

    top = best[best.team != "CSK"].head(8).iloc[::-1]
    y = range(len(top))
    bars = ax2.barh(list(y), top.strike_rate, height=0.62, color=T.NAVY, edgecolor="white")
    for b, (_, r) in zip(bars, top.iterrows()):
        ax2.text(b.get_width() + 2, b.get_y() + b.get_height() / 2, f"{r.strike_rate:.1f}", va="center",
                 fontsize=10, fontweight=600)
    ax2.set_yticks(list(y), [f"{r.batter} ({r.team})" for _, r in top.iterrows()])
    lg = best.league_sr.iloc[0]
    ax2.axvline(lg, color=T.ORANGE, linewidth=1.2, linestyle=(0, (4, 3)))
    ax2.text(lg + 2, -1.0, f"all batters {lg:.1f}", color=T.ORANGE_TEXT, fontsize=9.5, ha="left", va="center")
    csk_sr = m[("CSK", "spin")]
    ax2.axvline(csk_sr, color=T.YELLOW_EDGE, linewidth=1.2, linestyle=(0, (4, 3)))
    ax2.text(csk_sr - 2, -1.0, f"CSK {csk_sr:.1f}", color=T.YELLOW_EDGE, fontsize=9.5, ha="right", va="center")
    ax2.set_xlim(0, top.strike_rate.max() * 1.15)
    ax2.set_ylim(-1.5, len(top) - 0.4)
    ax2.set_xlabel("Strike rate against spin, overs 7–15")
    ax2.xaxis.grid(True)
    ax2.spines["left"].set_visible(False)
    ax2.tick_params(axis="y", length=0)
    ax2.set_title("Fastest against spin from other teams" + ("*" if TITLES else ""), loc="left", fontsize=11.5,
                  fontweight=500, pad=10)                            # without titles, the caption explains the *
    title(fig, "In the middle overs, CSK's problem is spin",
          "IPL 2024–26. *At least 60 balls of spin in overs 7–15, and dismissed less often than "
          "the league average.")
    fig.subplots_adjust(top=0.82, wspace=0.75)
    save(fig, "fig1b_middle_overs_spin")


def fig2_death_finishers():
    d = q.run(q.Q2_DEATH_BATTERS, min_balls=60)
    d = d[d.gets_out_less == 1].reset_index(drop=True)
    d["rank"] = d.index + 1
    show = d.head(10)
    csk = d[(d.team == "CSK") & (d["rank"] > 10)]
    show = pd.concat([show, csk])
    show = show.iloc[::-1].reset_index(drop=True)
    fig, ax = plt.subplots(figsize=(W, H))
    colors = [T.YELLOW if t == "CSK" else T.NAVY for t in show.team]
    edges = [T.YELLOW_EDGE if t == "CSK" else "white" for t in show.team]
    bars = ax.barh(range(len(show)), show.strike_rate, height=0.66, color=colors, edgecolor=edges)
    for b, (_, r) in zip(bars, show.iterrows()):
        ax.text(b.get_width() + 2, b.get_y() + b.get_height() / 2,
                f"{r.strike_rate:.1f}   ({r.balls_per_out:.1f} balls per dismissal)" if r.outs else
                f"{r.strike_rate:.1f}", va="center", fontsize=9.5, color=INK, zorder=5,
                bbox=dict(boxstyle="square,pad=0.15", facecolor="white", edgecolor="none"))
    ax.set_yticks(range(len(show)), [f"{int(r['rank'])}. {r.batter} ({r.team})" for _, r in show.iterrows()])
    lg = d.league_sr.iloc[0]
    ax.axvline(lg, color=T.ORANGE, linewidth=1.2, linestyle=(0, (4, 3)))
    ax.text(lg + 1.5, len(show) - 0.45, f"league average {lg:.1f}", color=T.ORANGE_TEXT, fontsize=9.5,
            va="bottom")                                             # above the top bar, clear of the bar labels
    if len(csk):
        ax.axhline(len(csk) - 0.5, color=AXIS, linewidth=0.8)
    ax.set_xlim(0, show.strike_rate.max() * 1.42)
    ax.set_ylim(-0.6, len(show) + 0.35)
    ax.set_xlabel("Strike rate in overs 16–20 (runs per 100 balls)")
    ax.xaxis.grid(True)
    ax.spines["left"].set_visible(False)
    ax.tick_params(axis="y", length=0)
    title(fig, f"The best death-over finishers play elsewhere; CSK's best ranks {A.ordinal(int(csk['rank'].min()))}"
          if len(csk) else "The best death-over finishers",
          f"IPL 2024–26. Batters with at least 60 balls in overs 16–20 who were dismissed less often than "
          f"the league average ({len(d)} batters)")
    fig.subplots_adjust(top=0.84)
    save(fig, "fig2_death_finishers")


def fig3_powerplay_bowlers():
    p = q.run(q.Q3_POWERPLAY_BOWLERS, min_balls=120).reset_index(drop=True)
    fig, ax = plt.subplots(figsize=(W, H))
    oth, ck = p[p.team != "CSK"], p[p.team == "CSK"]
    size = lambda s: 18 + s.wkts * 7                                          # noqa: E731
    ax.scatter(oth.economy, oth.dot_pct, s=size(oth), color=T.NAVY, alpha=0.85, edgecolor="white", linewidth=1,
               label="Other teams", zorder=3)
    ax.scatter(ck.economy, ck.dot_pct, s=size(ck), color=T.YELLOW, edgecolor=T.NAVY, linewidth=1.2, label="CSK",
               zorder=4)
    ax.set_xlim(p.economy.max() + 0.3, p.economy.min() - 0.55)      # reversed: cheaper bowlers to the right
    ax.set_ylim(p.dot_pct.min() - 2, p.dot_pct.max() + 5)         # headroom for the names
    ax.set_xlabel("Economy: runs conceded per over (further right is better)")
    ax.set_ylabel("Dot balls, % of legal balls")
    ax.grid(True)
    show = p.index < 3                                   # the top three, plus every CSK bowler
    labels = [f"{r.bowler} ({int(r.Index) + 1})" if (show[r.Index] or r.team == "CSK") else ""
              for r in p.itertuples()]
    best_csk = [int(ck.index.min())]                     # the bowler the title names is named early
    order = [0] + best_csk + [i for i in p.index if show[i] and i != 0] + [i for i in ck.index if i not in best_csk] \
        + [i for i in p.index if not show[i] and i not in ck.index]
    leg = ax.legend(frameon=False, loc="upper left", markerscale=0.7)
    title(fig, "Powerplay bowling: CSK's best, Khaleel Ahmed, ranks "
          f"{A.ordinal(int(ck.index.min()) + 1)} of {len(p)}",
          "IPL 2024–26, overs 1–6, at least 120 legal balls. Dot size = wickets; (n) = overall rank "
          "(economy, dot balls and wickets)")
    fig.subplots_adjust(top=0.84)
    place_labels(ax, [p.economy[i] for i in order], [p.dot_pct[i] for i in order], [labels[i] for i in order],
                 sizes=[size(p.loc[[i]]).iloc[0] for i in order], avoid=[leg])
    save(fig, "fig3_powerplay_bowlers")


def fig4_wicket_dependence():
    dep = q.run(q.Q4_DEPENDENCE)
    wk = dep[dep.what == "wickets"].copy()
    wk["who"] = wk.team.where(wk.team == "CSK", "rest")
    s = wk.groupby(["year", "phase_name", "who"]).top2_share.mean().unstack("who")
    fig, axes = plt.subplots(1, 3, figsize=(W, H), sharey=True)
    w = 0.36
    for ax, year in zip(axes, [2024, 2025, 2026]):
        sub = s.loc[year].reindex(["Powerplay", "Middle", "Death"])
        b1 = ax.bar([i - w / 2 - 0.01 for i in range(3)], sub.CSK, w, color=T.YELLOW, edgecolor=T.YELLOW_EDGE,
                    label="CSK")
        ax.bar([i + w / 2 + 0.01 for i in range(3)], sub.rest, w, color=T.NAVY, edgecolor="white",
               label="Other nine teams (average)")
        for b, v in zip(b1, sub.CSK):
            ax.text(b.get_x() + b.get_width() / 2, v + 1.5, f"{v:.0f}", ha="center", va="bottom", fontsize=10,
                    fontweight=600)
        ax.set_xticks(range(3), ["Powerplay", "Middle", "Death"])
        ax.set_title(str(year), fontsize=12, fontweight=600, color=INK)
        ax.set_ylim(0, 100)
        ax.yaxis.grid(True)
        ax.tick_params(axis="x", length=0)
    axes[0].set_ylabel("% of the team's wickets taken by its top two")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, frameon=False, loc="upper right", ncol=2, bbox_to_anchor=(1.0, 0.905))
    higher = int((s.CSK > s.rest).sum())
    title(fig, f"CSK leaned on two bowlers more than other teams did ({higher} of 9 times)",
          "Share of each team's wickets taken by its top two wicket-takers, by phase and season")
    fig.subplots_adjust(top=0.78, wspace=0.08)
    save(fig, "fig4_wicket_dependence")


def fig5_chepauk():
    vs = q.run(q.Q5_VENUE_SPIN).sort_values("run_rate", ascending=False).reset_index(drop=True)
    ch = q.run(q.Q5_CHEPAUK).set_index(["batters", "bowler_type"]).strike_rate
    fig, (ax, ax2) = plt.subplots(1, 2, figsize=(W, H), gridspec_kw={"width_ratios": [1.05, 0.95]})
    is_chep = vs.venue.str.startswith("MA Chidambaram")
    ax.hlines(range(len(vs)), 8.4, vs.run_rate, color=GRID, linewidth=1.2)
    ax.scatter(vs.run_rate, range(len(vs)), s=[80 if c else 46 for c in is_chep],
               color=[T.YELLOW if c else T.GREY for c in is_chep],
               edgecolor=[T.NAVY if c else "white" for c in is_chep], linewidth=1.2, zorder=3)
    for i, (rr, c) in enumerate(zip(vs.run_rate, is_chep)):
        ax.text(rr + 0.05, i, f"{rr:.2f}", va="center", fontsize=9.5, fontweight=600 if c else 400,
                color=INK if c else INK2)
    ax.set_yticks(range(len(vs)), [f"{c} (Chepauk)" if ch_ else c for c, ch_ in zip(vs.city, is_chep)])
    for lab, c in zip(ax.get_yticklabels(), is_chep):
        if c:
            lab.set_fontweight(600)
            lab.set_color(INK)
    ax.set_xlim(8.4, vs.run_rate.max() + 0.35)
    ax.set_xlabel("Runs per over, all innings")
    ax.xaxis.grid(True)
    ax.spines["left"].set_visible(False)
    ax.tick_params(axis="y", length=0)
    ax.set_title("Run rate at each ground (at least five matches)", loc="left", fontsize=11.5, fontweight=500,
                 pad=10)
    w = 0.36
    for i, bt in enumerate(["pace", "spin"]):
        c, v = ch[("CSK batters", bt)], ch[("Visiting batters", bt)]
        b1 = ax2.bar(i - w / 2 - 0.01, c, w, color=T.YELLOW, edgecolor=T.YELLOW_EDGE,
                     label="CSK batters" if i == 0 else None)
        b2 = ax2.bar(i + w / 2 + 0.01, v, w, color=T.NAVY, edgecolor="white",
                     label="Visiting batters" if i == 0 else None)
        for b, val in ((b1, c), (b2, v)):
            ax2.text(b[0].get_x() + b[0].get_width() / 2, val + 2, f"{val:.1f}", ha="center", va="bottom",
                     fontsize=10.5, fontweight=600)
    ax2.set_xticks([0, 1], ["Against pace", "Against spin"])
    ax2.set_ylim(0, 175)
    ax2.set_ylabel("Strike rate at Chepauk")
    ax2.yaxis.grid(True)
    ax2.tick_params(axis="x", length=0)
    ax2.legend(frameon=False, loc="upper right", ncol=1)
    ax2.set_title("At Chepauk: CSK versus visiting batters", loc="left", fontsize=11.5, fontweight=500, pad=10)
    rank = int(vs.index[is_chep][0]) + 1
    title(fig, "Chepauk is the hardest ground to score at, and CSK handle its spin no better than visitors",
          f"IPL 2024–26. Chepauk ranks {A.ordinal(rank)} of {len(vs)} grounds for run rate "
          f"(1st = highest)")
    fig.subplots_adjust(top=0.82, wspace=0.42)
    save(fig, "fig5_chepauk")


def main():
    for f in (fig0_over_by_over, fig1_phase_gaps, fig1b_middle_overs_spin, fig2_death_finishers,
              fig3_powerplay_bowlers, fig4_wicket_dependence, fig5_chepauk):
        f()
        print(f"  figures/{f.__name__}.png and .pdf")


if __name__ == "__main__":
    main()
