# Builds every number, table and figure in the IEEE report from the project's own queries,
# so nothing in the report is copied by hand.
#   python report/make_report_assets.py      (then compile report/csk_ipl_report.tex)
# Writes report/generated/*.tex (numbers and tables) and report/figures/*.pdf

import math
import sys
import warnings
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt          # noqa: E402
import pandas as pd                      # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore")

import app as A                          # noqa: E402
import queries as q                      # noqa: E402
import theme as T                        # noqa: E402

GEN = ROOT / "report" / "generated"
FIG = ROOT / "report" / "figures"
GEN.mkdir(parents=True, exist_ok=True)
FIG.mkdir(parents=True, exist_ok=True)

ALL = q.ALL_SEASONS
MACROS = {}


def macro(name, value):
    MACROS[name] = value


def tex(s):
    """escape text for LaTeX"""
    return (str(s).replace("\\", r"\textbackslash{}").replace("&", r"\&").replace("%", r"\%")
            .replace("_", r"\_").replace("#", r"\#"))


def num(x, d=2, sign=False):
    """number for LaTeX, with a real minus sign"""
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "--"
    s = f"{x:+.{d}f}" if sign else f"{x:.{d}f}"
    return s.replace("-", "$-$") if s.startswith("-") else s


# ------------------------------------------------------------------ figure style (IEEE: small, serif)
plt.rcParams.update({
    "font.family": "serif", "font.serif": ["Liberation Serif", "Times New Roman", "DejaVu Serif"],
    "font.size": 8, "axes.titlesize": 8, "axes.labelsize": 8, "xtick.labelsize": 7, "ytick.labelsize": 7,
    "legend.fontsize": 7, "axes.spines.top": False, "axes.spines.right": False,
    "axes.edgecolor": "#8A94A6", "axes.linewidth": 0.6, "xtick.color": "#3A4660", "ytick.color": "#3A4660",
    "axes.labelcolor": "#1B2A4A", "grid.color": "#E2E7F0", "grid.linewidth": 0.5,
    "pdf.fonttype": 42, "savefig.bbox": "tight", "savefig.pad_inches": 0.02,
})
COL = 3.45     # IEEE single column width, inches
WIDE = 7.0     # IEEE double column width, inches


def save(fig, name):
    fig.savefig(FIG / f"{name}.pdf")
    plt.close(fig)


# ------------------------------------------------------------------ dataset scope
con = q.get_con()
scope = pd.read_sql_query("""
    SELECT (SELECT COUNT(*) FROM matches) AS matches,
           (SELECT COUNT(*) FROM matches WHERE cricsheet_id IS NOT NULL) AS with_balls,
           (SELECT COUNT(*) FROM matches WHERE winner_id IS NULL) AS no_result,
           (SELECT COUNT(*) FROM innings) AS innings,
           (SELECT COUNT(*) FROM deliveries) AS deliveries,
           (SELECT SUM(legal) FROM v_balls) AS legal,
           (SELECT COUNT(*) FROM players) AS players,
           (SELECT COUNT(*) FROM venues) AS venues,
           (SELECT COUNT(*) FROM teams) AS teams,
           (SELECT COUNT(*) FROM lineups) AS lineups""", con).iloc[0]
for k, v in scope.items():
    macro(f"n{k.replace('_', '').capitalize()}", f"{int(v):,}")

rec = pd.read_sql_query("""
    SELECT s.year, SUM(CASE WHEN winner_id = 8 THEN 1 ELSE 0 END) AS won, COUNT(*) AS n
    FROM matches m JOIN seasons s USING (season_id)
    WHERE (team1_id = 8 OR team2_id = 8) AND winner_id IS NOT NULL AND cricsheet_id IS NOT NULL
    GROUP BY s.year""", con)
assert pd.read_sql_query("SELECT team_id FROM teams WHERE short_name = 'CSK'", con).team_id[0] == 8
macro("cskWon", str(int(rec.won.sum())))
macro("cskDecided", str(int(rec.n.sum())))
YEAR_WORD = {2024: "TwentyFour", 2025: "TwentyFive", 2026: "TwentySix"}
for r in rec.itertuples():
    macro(f"cskWon{YEAR_WORD[r.year]}", str(int(r.won)))
    macro(f"cskPlayed{YEAR_WORD[r.year]}", str(int(r.n)))

missing = pd.read_sql_query("SELECT COUNT(*) AS n FROM v_balls WHERE bowler_type IS NULL", con).n[0]
macro("ballsNoStyle", str(int(missing)))

# database tables (Table I)
rows = []
for name, purpose in [
        ("seasons", "IPL seasons 2024, 2025, 2026"), ("teams", "The ten franchises"),
        ("venues", "Grounds with their city"), ("players", "Players, batting hand, bowling style"),
        ("bowling_styles", "Style name and pace/spin class"), ("phases", "Powerplay, middle, death overs"),
        ("matches", "Fixtures, toss, result, source IDs"), ("innings", "Batting and bowling team per innings"),
        ("deliveries", "One row per ball, extras and wickets"), ("lineups", "Playing XI for each match")]:
    n = pd.read_sql_query(f"SELECT COUNT(*) AS n FROM {name}", con).n[0]
    rows.append(rf"\texttt{{{tex(name)}}} & {tex(purpose)} & {int(n):,} \\")
(GEN / "table_schema.tex").write_text("\n".join(rows) + "\n")
con.close()

# ------------------------------------------------------------------ Q1 phase gaps (Table II, Fig. 3)
g = q.run(q.Q1_PHASE_GAPS)
rows = []
for season in ["2024", "2025", "2026", ALL]:
    d = g[g.season == season].set_index("phase_name")
    label = season.replace("-", "--")
    first = True
    for ph in ["Powerplay", "Middle", "Death"]:
        r = d.loc[ph]
        lead = rf"\multirow{{3}}{{*}}{{{label}}}" if first else ""
        rows.append(f"{lead} & {ph} & {num(r.csk_bat_rr)} & {num(r.league_bat_rr)} & {num(r.bat_gap, sign=True)} & "
                    f"{num(r.csk_bowl_econ)} & {num(r.league_bowl_econ)} & {num(r.bowl_gap, sign=True)} \\\\")
        first = False
    rows.append(r"\midrule" if season != ALL else "")
(GEN / "table_phase_gaps.tex").write_text("\n".join(x for x in rows if x) + "\n")

pooled = g[g.season == ALL].set_index("phase_name")
for ph, key in [("Powerplay", "Pp"), ("Middle", "Mid"), ("Death", "Death")]:
    macro(f"batGap{key}", num(pooled.loc[ph].bat_gap, sign=True))
    macro(f"bowlGap{key}", num(pooled.loc[ph].bowl_gap, sign=True))
    macro(f"batGapAbs{key}", num(abs(pooled.loc[ph].bat_gap)))
macro("cskBatRrMid", num(pooled.loc["Middle"].csk_bat_rr))
macro("lgBatRrMid", num(pooled.loc["Middle"].league_bat_rr))
by_season = g[g.season != ALL]
worst25 = by_season[by_season.season == "2025"].bat_gap.max()
macro("batGapSmallestTwentyFive", num(worst25, sign=True))
d26 = g[g.season == "2026"].set_index("phase_name")
macro("bowlGapDeathTwentySix", num(d26.loc["Death"].bowl_gap, sign=True))

fig, ax = plt.subplots(figsize=(COL, 2.15))
x = range(3)
w = 0.36
bat = [pooled.loc[p].bat_gap for p in ["Powerplay", "Middle", "Death"]]
bowl = [pooled.loc[p].bowl_gap for p in ["Powerplay", "Middle", "Death"]]
b1 = ax.bar([i - w / 2 for i in x], bat, w, color=T.ORANGE, label="Batting (CSK minus league run rate)")
b2 = ax.bar([i + w / 2 for i in x], bowl, w, color=T.NAVY, label="Bowling (league minus CSK economy)")
for bars, vals in [(b1, bat), (b2, bowl)]:
    for bar, v in zip(bars, vals):
        ax.annotate(num(v, sign=True).replace("$-$", "−"), (bar.get_x() + bar.get_width() / 2, v),
                    xytext=(0, 3 if v >= 0 else -3), textcoords="offset points", ha="center",
                    va="bottom" if v >= 0 else "top", fontsize=7, color="#1B2A4A")
ax.axhline(0, color="#1B2A4A", lw=0.7)
ax.set_xticks(list(x), ["Powerplay (1--6)".replace("--", "–"), "Middle (7–15)", "Death (16–20)"])
ax.set_ylabel("Runs per over vs. league")
ax.set_ylim(-1.05, 1.45)
ax.grid(axis="y")
ax.set_axisbelow(True)
ax.legend(loc="upper left", frameon=False, ncol=1, bbox_to_anchor=(0, 1.02))
save(fig, "fig_phase_gaps")

# ------------------------------------------------------------------ over-by-over gap (Fig. 2)
ov = q.run(q.Q1_OVER_GAPS)
ov["gap"] = (ov.csk_rr - ov.league_rr).round(2)
behind = int((ov.gap < 0).sum())
worst = ov.loc[ov.gap.idxmin()]
macro("oversBehind", str(behind))
macro("worstOver", str(int(worst.over_no)))
macro("worstOverGap", num(worst.gap, sign=True))
macro("worstOverCsk", num(worst.csk_rr))
macro("worstOverLg", num(worst.league_rr))
o17 = ov.set_index("over_no").loc[17]
macro("overSeventeenGap", num(o17.gap, sign=True))
macro("overTwentyGap", num(ov.set_index("over_no").loc[20].gap, sign=True))

fig, ax = plt.subplots(figsize=(COL, 1.75))
colors = [T.ORANGE if v < 0 else T.CERULEAN for v in ov.gap]
ax.bar(ov.over_no, ov.gap, 0.72, color=colors)
ax.axhline(0, color="#1B2A4A", lw=0.7)
for edge in (6.5, 15.5):
    ax.axvline(edge, color="#8A94A6", lw=0.6, ls=(0, (3, 2)))
for x0, label in [(3.5, "Powerplay"), (11, "Middle overs"), (18, "Death")]:
    ax.text(x0, 1.15, label, ha="center", va="bottom", fontsize=7, color="#3A4660")
ax.set_xticks(range(1, 21))
ax.set_xlim(0.4, 20.6)
ax.set_ylim(-2.9, 1.45)
ax.set_xlabel("Over")
ax.set_ylabel("Runs per over vs. league")
ax.grid(axis="y")
ax.set_axisbelow(True)
save(fig, "fig_over_gaps")

# ------------------------------------------------------------------ Q1b middle overs vs spin (Fig. 4, Table III)
mt = q.run(q.Q1B_MIDDLE_BY_TYPE).set_index(["batters", "bowler_type"])
for bt in ("spin", "pace"):
    macro(f"midSr{bt.capitalize()}Csk", num(mt.loc[("CSK", bt)].strike_rate, 1))
    macro(f"midSr{bt.capitalize()}Lg", num(mt.loc[("Rest of league", bt)].strike_rate, 1))
    macro(f"midGap{bt.capitalize()}",
          num(mt.loc[("CSK", bt)].strike_rate - mt.loc[("Rest of league", bt)].strike_rate, 1, sign=True))
    macro(f"midBdry{bt.capitalize()}Csk", num(mt.loc[("CSK", bt)].boundary_pct, 1))
    macro(f"midBdry{bt.capitalize()}Lg", num(mt.loc[("Rest of league", bt)].boundary_pct, 1))
    macro(f"midDot{bt.capitalize()}Csk", num(mt.loc[("CSK", bt)].dot_pct, 1))
    macro(f"midDot{bt.capitalize()}Lg", num(mt.loc[("Rest of league", bt)].dot_pct, 1))
    macro(f"midBpo{bt.capitalize()}Csk", num(mt.loc[("CSK", bt)].balls_per_out, 1))
    macro(f"midBpo{bt.capitalize()}Lg", num(mt.loc[("Rest of league", bt)].balls_per_out, 1))
macro("midSpinBallsCsk", f"{int(mt.loc[('CSK', 'spin')].balls):,}")
for season, key in [("2024", "TwentyFour"), ("2025", "TwentyFive"), ("2026", "TwentySix")]:
    m = q.run(q.Q1B_MIDDLE_BY_TYPE, season=season).set_index(["batters", "bowler_type"]).strike_rate
    macro(f"midGapSpin{key}", num(m[("CSK", "spin")] - m[("Rest of league", "spin")], 1, sign=True))

fig, ax = plt.subplots(figsize=(COL, 1.8))
cats = ["Against pace", "Against spin"]
csk_v = [mt.loc[("CSK", "pace")].strike_rate, mt.loc[("CSK", "spin")].strike_rate]
lg_v = [mt.loc[("Rest of league", "pace")].strike_rate, mt.loc[("Rest of league", "spin")].strike_rate]
w = 0.34
bc = ax.bar([i - w / 2 for i in range(2)], csk_v, w, color=T.YELLOW, edgecolor=T.YELLOW_EDGE, lw=0.6, label="CSK")
bl = ax.bar([i + w / 2 for i in range(2)], lg_v, w, color=T.NAVY, label="Rest of league")
for bars in (bc, bl):
    for bar in bars:
        ax.annotate(f"{bar.get_height():.1f}", (bar.get_x() + bar.get_width() / 2, bar.get_height()),
                    xytext=(0, 2), textcoords="offset points", ha="center", va="bottom", fontsize=7)
ax.set_xticks(range(2), cats)
ax.set_ylabel("Strike rate, overs 7–15")
ax.set_ylim(0, 192)
ax.grid(axis="y")
ax.set_axisbelow(True)
ax.legend(frameon=False, ncol=2, loc="upper left")
save(fig, "fig_middle_spin")

csk = q.run(q.Q1B_CSK_VS_SPIN, min_balls=60)
rows = [f"{tex(r.batter)} & {int(r.balls)} & {num(r.strike_rate, 1)} & {num(r.sr_vs_league, 1, sign=True)} & "
        f"{num(r.dot_pct, 1)} \\\\" for r in csk.itertuples()]
(GEN / "table_csk_spin.tex").write_text("\n".join(rows) + "\n")
g_row = csk.set_index("batter")
for name, key in [("Ruturaj Gaikwad", "Gaikwad"), ("Ravindra Jadeja", "Jadeja"), ("Shivam Dube", "Dube")]:
    macro(f"sr{key}", num(g_row.loc[name].strike_rate, 1))
    macro(f"srVs{key}", num(g_row.loc[name].sr_vs_league, 1, sign=True))
    macro(f"balls{key}", str(int(g_row.loc[name].balls)))

best = q.run(q.Q5_BEST_VS_TYPE, bowl_type="spin", phase="Middle", min_balls=60)
best = best[best.gets_out_less == 1]
targets = best[best.team != "CSK"].head(6)
rows = [f"{i}. {tex(r.batter)} & {tex(r.team)} & {int(r.balls)} & {num(r.strike_rate, 1)} & "
        f"{'--' if pd.isna(r.balls_per_out) else num(r.balls_per_out, 1)} \\\\"
        for i, r in enumerate(targets.itertuples(), 1)]
(GEN / "table_spin_targets.tex").write_text("\n".join(rows) + "\n")
macro("midLgBpo", num(best.league_balls_per_out.iloc[0], 1))
macro("midLgSr", num(best.league_sr.iloc[0], 1))
macro("spinTargetOne", tex(targets.iloc[0].batter))
macro("spinTargetOneSr", num(targets.iloc[0].strike_rate, 1))
macro("spinPoolSize", str(len(best)))

# scatter of the spin-hitting pool (Fig. 5)
fig, ax = plt.subplots(figsize=(WIDE, 2.75))
pool = best.copy()
pool["bpo"] = pool.balls_per_out.fillna(pool.balls)
oth, ck = pool[pool.team != "CSK"], pool[pool.team == "CSK"]
ax.scatter(oth.bpo, oth.strike_rate, s=18, color=T.NAVY, edgecolor="white", lw=0.5, label="Other teams", zorder=3)
ax.scatter(ck.bpo, ck.strike_rate, s=26, color=T.YELLOW, edgecolor=T.NAVY, lw=0.7, label="CSK", zorder=4)
ax.axhline(pool.league_sr.iloc[0], color="#56637C", lw=0.7, ls=(0, (4, 3)))
ax.axvline(pool.league_balls_per_out.iloc[0], color="#56637C", lw=0.7, ls=(0, (4, 3)))
# names: the top 10 by strike rate plus every CSK batter. Each name tries eight spots around its dot and takes
# the first that touches no other name, no dot, no reference line label and stays inside the axes; measured on
# the real rendered text, so nothing overlaps in the PDF.
pool = pool.reset_index(drop=True)
ax.set_ylim(pool.strike_rate.min() - 8, pool.strike_rate.max() + 8)
ax.set_xlim(pool.bpo.min() - 3, pool.bpo.max() + 3)
lg_sr, lg_bpo = pool.league_sr.iloc[0], pool.league_balls_per_out.iloc[0]
t1 = ax.text(pool.bpo.max() + 2.5, lg_sr + 1, f"league average {lg_sr:.1f}", fontsize=6.5, color="#56637C",
             ha="right", va="bottom")
t2 = ax.text(lg_bpo + 0.5, pool.strike_rate.max() + 7, f"league average {lg_bpo:.1f}", fontsize=6.5,
             color="#56637C", ha="left", va="top")
fig.canvas.draw()
renderer = fig.canvas.get_renderer()
axbox = ax.get_window_extent(renderer)
taken = [t1.get_window_extent(renderer).expanded(1.05, 1.2), t2.get_window_extent(renderer).expanded(1.05, 1.2)]
pts = ax.transData.transform(pool[["bpo", "strike_rate"]].to_numpy())
R = 3.2 * fig.dpi / 72        # marker radius in display units
SPOTS = [((0, 4), "center", "bottom"), ((4.5, 0), "left", "center"), ((-4.5, 0), "right", "center"),
         ((0, -4), "center", "top"), ((3, 3), "left", "bottom"), ((-3, 3), "right", "bottom"),
         ((3, -3), "left", "top"), ((-3, -3), "right", "top")]


def overlaps(bb, i):
    if bb.x0 < axbox.x0 or bb.x1 > axbox.x1 or bb.y0 < axbox.y0 or bb.y1 > axbox.y1:
        return True
    if any(bb.overlaps(t) for t in taken):
        return True
    return any(j != i and bb.x0 - R < x < bb.x1 + R and bb.y0 - R < y < bb.y1 + R for j, (x, y) in enumerate(pts))


wanted = pool[(pool.strike_rate.rank(ascending=False) <= 10) | (pool.team == "CSK")]
order = list(wanted[wanted.team == "CSK"].index) + list(wanted[wanted.team != "CSK"].index)
for i in order:
    r = pool.loc[i]
    for (dx, dy), ha, va in SPOTS:
        a = ax.annotate(r.batter, (r.bpo, r.strike_rate), xytext=(dx, dy), textcoords="offset points",
                        fontsize=6.5, ha=ha, va=va, color="#1B2A4A")
        bb = a.get_window_extent(renderer)
        if not overlaps(bb, i):
            taken.append(bb)
            break
        a.remove()
    else:
        print("no room for", r.batter)

ax.set_xlabel("Balls per dismissal against spin, overs 7–15 (never dismissed: balls faced)")
ax.set_ylabel("Strike rate against spin")
ax.grid(True)
ax.set_axisbelow(True)
ax.legend(frameon=False, loc="lower right")
save(fig, "fig_spin_pool")

# ------------------------------------------------------------------ Q2 death finishers (Table IV)
d2 = q.run(q.Q2_DEATH_BATTERS, min_balls=60)
d2g = d2[d2.gets_out_less == 1].reset_index(drop=True)
rows = []
for i, r in d2g.head(6).iterrows():
    rows.append(f"{i + 1}. {tex(r.batter)} & {tex(r.team)} & {int(r.balls)} & {num(r.strike_rate, 1)} & "
                f"{'--' if pd.isna(r.balls_per_out) else num(r.balls_per_out, 1)} & {num(r.boundary_pct, 1)} \\\\")
ci = d2g.index[d2g.team == "CSK"]
if len(ci):
    r = d2g.loc[ci[0]]
    rows.append(r"\midrule")
    rows.append(f"{ci[0] + 1}. {tex(r.batter)} & {tex(r.team)} & {int(r.balls)} & {num(r.strike_rate, 1)} & "
                f"{'--' if pd.isna(r.balls_per_out) else num(r.balls_per_out, 1)} & {num(r.boundary_pct, 1)} \\\\")
    macro("deathCskBest", tex(r.batter))
    macro("deathCskBestRank", A.ordinal(int(ci[0]) + 1))
    macro("deathCskBestSr", num(r.strike_rate, 1))
(GEN / "table_death.tex").write_text("\n".join(rows) + "\n")
macro("deathPool", str(len(d2g)))
macro("deathLgSr", num(d2.league_sr.iloc[0], 1))
macro("deathLgBpo", num(d2.league_balls_per_out.iloc[0], 1))
macro("deathTop", tex(d2g.iloc[0].batter))
macro("deathTopSr", num(d2g.iloc[0].strike_rate, 1))

# ------------------------------------------------------------------ Q3 powerplay bowlers (Table V)
p3 = q.run(q.Q3_POWERPLAY_BOWLERS, min_balls=120).reset_index(drop=True)
rows = []
for i, r in p3.head(6).iterrows():
    rows.append(f"{i + 1}. {tex(r.bowler)} & {tex(r.team)} & {num(r.overs, 1)} & {int(r.wkts)} & {num(r.economy)} & "
                f"{num(r.dot_pct, 1)} & {num(r.overall_rank, 1)} \\\\")
cj = p3.index[p3.team == "CSK"]
r = p3.loc[cj[0]]
rows.append(r"\midrule")
rows.append(f"{cj[0] + 1}. {tex(r.bowler)} & {tex(r.team)} & {num(r.overs, 1)} & {int(r.wkts)} & {num(r.economy)} & "
            f"{num(r.dot_pct, 1)} & {num(r.overall_rank, 1)} \\\\")
(GEN / "table_powerplay.tex").write_text("\n".join(rows) + "\n")
macro("ppPool", str(len(p3)))
macro("ppTop", tex(p3.iloc[0].bowler))
macro("ppTopEcon", num(p3.iloc[0].economy))
macro("ppTopWkts", str(int(p3.iloc[0].wkts)))
macro("ppCskBest", tex(r.bowler))
macro("ppCskBestRank", A.ordinal(int(cj[0]) + 1))
macro("ppCskCount", str(int((p3.team == "CSK").sum())))

# ------------------------------------------------------------------ Q4 dependence on stars (Fig. 6, text)
dep = q.run(q.Q4_DEPENDENCE)
dep["who"] = dep.team.where(dep.team == "CSK", "avg")
share = dep.groupby(["what", "year", "phase_name", "who"]).top2_share.mean().unstack("who")
wk = share.loc["wickets"]
rn = share.loc["runs"]
macro("wkShareCskPpTwentyFive", num(wk.loc[(2025, "Powerplay"), "CSK"], 1))
macro("wkShareAvgPpTwentyFive", num(wk.loc[(2025, "Powerplay"), "avg"], 1))
macro("wkShareCskDeathTwentySix", num(wk.loc[(2026, "Death"), "CSK"], 1))
macro("wkShareAvgDeathTwentySix", num(wk.loc[(2026, "Death"), "avg"], 1))
higher_wk = int((wk.CSK > wk.avg).sum())
lower_rn = int((rn.CSK < rn.avg).sum())
macro("wkHigherCount", str(higher_wk))
macro("rnLowerCount", str(lower_rn))
macro("rnShareCskPpTwentySix", num(rn.loc[(2026, "Powerplay"), "CSK"], 1))
macro("rnShareAvgPpTwentySix", num(rn.loc[(2026, "Powerplay"), "avg"], 1))

fig, axes = plt.subplots(1, 3, figsize=(WIDE, 1.85), sharey=True)
for ax, year in zip(axes, [2024, 2025, 2026]):
    sub = wk.loc[year].reindex(["Powerplay", "Middle", "Death"])
    w = 0.36
    ax.bar([i - w / 2 for i in range(3)], sub.CSK, w, color=T.YELLOW, edgecolor=T.YELLOW_EDGE, lw=0.6, label="CSK")
    ax.bar([i + w / 2 for i in range(3)], sub.avg, w, color=T.NAVY, label="Other nine teams (mean)")
    for i, v in enumerate(sub.CSK):
        ax.annotate(f"{v:.0f}", (i - w / 2, v), xytext=(0, 2), textcoords="offset points", ha="center", fontsize=6.5)
    ax.set_xticks(range(3), ["Powerplay", "Middle", "Death"])
    ax.set_title(str(year), fontsize=8, color="#1B2A4A")
    ax.set_ylim(0, 100)
    ax.grid(axis="y")
    ax.set_axisbelow(True)
axes[0].set_ylabel("% of team wickets by top two")
handles, labels = axes[0].get_legend_handles_labels()
fig.legend(handles, labels, frameon=False, ncol=2, loc="upper center", bbox_to_anchor=(0.5, 1.07))
fig.tight_layout(w_pad=1.0)
save(fig, "fig_wicket_dependence")

# with / without (Table VI)
ww = A.with_without_table()
big = ww[ww.missed >= A.SMALL_SAMPLE]
def rng(x):
    return tex(x.replace("%", "")).replace("-", "--")


rows = [f"{tex(r.player)} & {int(r.played)} & {num(r.win_pct_with, 1)} & {rng(r.range_with)} & {int(r.missed)} & "
        f"{num(r.win_pct_without, 1)} & {rng(r.range_without)} \\\\" for r in big.itertuples()]
(GEN / "table_with_without.tex").write_text("\n".join(rows) + "\n")
macro("wwTested", str(len(big)))
macro("wwClear", str(int((big.verdict != "no clear difference").sum())))
macro("wwSmall", str(int(((ww.missed > 0) & (ww.missed < A.SMALL_SAMPLE)).sum())))
macro("wwNever", str(int((ww.missed == 0).sum())))
macro("smallSample", str(A.SMALL_SAMPLE))

# ------------------------------------------------------------------ Q5 Chepauk (text)
ch = q.run(q.Q5_CHEPAUK).set_index(["batters", "bowler_type"])
for who, k in [("CSK batters", "Csk"), ("Visiting batters", "Vis")]:
    for bt in ("pace", "spin"):
        macro(f"chep{k}{bt.capitalize()}", num(ch.loc[(who, bt)].strike_rate, 1))
vs = q.run(q.Q5_VENUE_SPIN).sort_values("run_rate").reset_index(drop=True)
chep = vs[vs.venue.str.startswith("MA Chidambaram")].iloc[0]
macro("chepRr", num(chep.run_rate))
macro("chepSpinPct", num(chep.spin_overs_pct, 1))
macro("nGrounds", str(len(vs)))
macro("highRrGround", tex(vs.iloc[-1].city))
macro("highRr", num(vs.iloc[-1].run_rate))
macro("spinPctMax", num(q.run(q.Q5_VENUE_SPIN).spin_overs_pct.max(), 1))
macro("spinPctMaxGround", tex(q.run(q.Q5_VENUE_SPIN).sort_values("spin_overs_pct").iloc[-1].city))
macro("chepSpinRank", A.ordinal(int(q.run(q.Q5_VENUE_SPIN).sort_values("spin_overs_pct", ascending=False)
                                     .reset_index(drop=True).index[
    q.run(q.Q5_VENUE_SPIN).sort_values("spin_overs_pct", ascending=False).reset_index(drop=True)
    .venue.str.startswith("MA Chidambaram")][0]) + 1))

# ------------------------------------------------------------------ write the macros
lines = ["% generated by report/make_report_assets.py - do not edit by hand"]
for k, v in MACROS.items():
    assert k.isalpha(), k
    lines.append(f"\\newcommand{{\\{k}}}{{{v}}}")
(GEN / "numbers.tex").write_text("\n".join(lines) + "\n")
print(f"{len(MACROS)} numbers, {len(list(GEN.glob('table_*.tex')))} tables, {len(list(FIG.glob('*.pdf')))} figures")
