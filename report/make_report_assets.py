# Builds every number, table and figure in the IEEE report from the project's own queries and scripts,
# so nothing in the report is typed in by hand.
#   python report/make_report_assets.py      (then: cd report && latexmk -pdf csk_ipl_report.tex)
# Writes report/generated/*.tex (numbers and table rows) and report/figures/fig*.pdf. The figures are the
# project's five visualizations from make_figures.py, drawn without their built-in titles because the
# report gives each one a caption.

import os
import re
import subprocess
import sys
import warnings
import zipfile
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore")

import app as A                          # noqa: E402
import queries as q                      # noqa: E402

GEN = ROOT / "report" / "generated"
FIG = ROOT / "report" / "figures"
GEN.mkdir(parents=True, exist_ok=True)
FIG.mkdir(parents=True, exist_ok=True)

ALL = q.ALL_SEASONS
MACROS = {}
YEAR_WORD = {2024: "TwentyFour", 2025: "TwentyFive", 2026: "TwentySix"}


def macro(name, value):
    assert name.isalpha(), name
    MACROS[name] = value


def tex(s):
    """escape text for LaTeX"""
    return (str(s).replace("\\", r"\textbackslash{}").replace("&", r"\&").replace("%", r"\%")
            .replace("_", r"\_").replace("#", r"\#"))


def num(x, d=2, sign=False):
    """number for LaTeX, with a real minus sign"""
    if x is None or pd.isna(x):
        return "--"
    s = f"{x:+.{d}f}" if sign else f"{x:.{d}f}"
    return s.replace("-", "$-$", 1) if s.startswith("-") else s


def write_rows(name, rows):
    (GEN / name).write_text("\n".join(r for r in rows if r) + "\n")


# ------------------------------------------------------------------ figures: the project's own five visuals
env = dict(os.environ, FIG_OUT=str(FIG), FIG_TITLES="0")
subprocess.run([sys.executable, str(ROOT / "make_figures.py")], env=env, check=True, stdout=subprocess.DEVNULL)

# ------------------------------------------------------------------ raw data and the database
con = q.get_con()
one = lambda sql: con.execute(sql).fetchone()[0]                     # noqa: E731

with zipfile.ZipFile(ROOT / "data" / "raw" / "ipl_json.zip") as z:
    macro("nZipFiles", f"{len(z.namelist()):,}")
flat = pd.read_csv(ROOT / "data" / "interim" / "deliveries_1nf.csv", nrows=1)
macro("nFlatCols", str(flat.shape[1]))
macro("nFlatRows", f"{sum(1 for _ in open(ROOT / 'data' / 'interim' / 'deliveries_1nf.csv')) - 1:,}")
macro("nFixtures", f"{len(pd.read_csv(ROOT / 'data' / 'raw' / 'cricketdata_fixtures.csv')):,}")
macro("nProfiles", f"{len(pd.read_csv(ROOT / 'data' / 'raw' / 'cricketdata_players.csv')):,}")

macro("nMatches", f"{one('SELECT COUNT(*) FROM matches'):,}")
macro("nWithballs", f"{one('SELECT COUNT(*) FROM matches WHERE cricsheet_id IS NOT NULL'):,}")
macro("nNoScorecard", str(one("SELECT COUNT(*) FROM matches WHERE cricsheet_id IS NULL")))
macro("nInnings", f"{one('SELECT COUNT(*) FROM innings'):,}")
macro("nDeliveries", f"{one('SELECT COUNT(*) FROM deliveries'):,}")
macro("nLegal", f"{one('SELECT SUM(legal) FROM v_balls'):,}")
macro("nPlayers", f"{one('SELECT COUNT(*) FROM players'):,}")
macro("nVenues", str(one("SELECT COUNT(*) FROM venues")))
macro("nTeams", str(one("SELECT COUNT(*) FROM teams")))
macro("nTables", str(one("SELECT COUNT(*) FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")))
macro("nViews", str(one("SELECT COUNT(*) FROM sqlite_master WHERE type = 'view'")))
macro("nIndexes", str(one("SELECT COUNT(*) FROM sqlite_master WHERE type = 'index' AND sql IS NOT NULL")))
macro("nExtras", f"{one('SELECT COUNT(*) FROM delivery_extras'):,}")
macro("nWickets", f"{one('SELECT COUNT(*) FROM wickets'):,}")
macro("nTwoExtras", str(one("SELECT COUNT(*) FROM (SELECT delivery_id FROM delivery_extras "
                            "GROUP BY delivery_id HAVING COUNT(*) > 1)")))
macro("ballsNoStyle", str(one("SELECT COUNT(*) FROM v_balls WHERE bowler_type IS NULL")))
macro("sqliteVersion", one("SELECT sqlite_version()"))

rec = pd.read_sql_query("""
    SELECT s.year, SUM(m.winner_id = t.team_id) AS won, COUNT(*) AS n
    FROM matches m
    JOIN seasons s ON s.season_id = m.season_id
    JOIN teams t ON t.short_name = 'CSK'
    WHERE (m.team1_id = t.team_id OR m.team2_id = t.team_id) AND m.winner_id IS NOT NULL
      AND m.cricsheet_id IS NOT NULL
    GROUP BY s.year ORDER BY s.year""", con)
macro("cskWon", str(int(rec.won.sum())))
macro("cskDecided", str(int(rec.n.sum())))
for r in rec.itertuples():
    macro(f"cskWon{YEAR_WORD[r.year]}", str(int(r.won)))
    macro(f"cskPlayed{YEAR_WORD[r.year]}", str(int(r.n)))
home = pd.read_sql_query("""
    SELECT SUM(v.name LIKE 'MA Chidambaram%') AS home, COUNT(*) AS n
    FROM matches m JOIN venues v ON v.venue_id = m.venue_id JOIN teams t ON t.short_name = 'CSK'
    WHERE (m.team1_id = t.team_id OR m.team2_id = t.team_id) AND m.cricsheet_id IS NOT NULL""", con).iloc[0]
macro("cskHomeGames", str(int(home.home)))
macro("cskAllGames", str(int(home.n)))

# the tables (Table in the appendix): name, key, what one row is, rows
SCHEMA = [
    ("seasons", "season\\_id", "One IPL season"),
    ("teams", "team\\_id", "One franchise"),
    ("venues", "venue\\_id", "One ground (name, city)"),
    ("phases", "phase\\_id", "Powerplay, middle or death overs"),
    ("bowling\\_styles", "bowling\\_style\\_id", "A style and its pace/spin class"),
    ("players", "player\\_id", "One player and his profile"),
    ("matches", "match\\_id", "One fixture: date, venue, toss, result"),
    ("lineups", "(match\\_id, player\\_id)", "A player in a match's XI"),
    ("innings", "innings\\_id", "One innings of a match"),
    ("deliveries", "delivery\\_id", "One ball: batter, bowler, runs"),
    ("delivery\\_extras", "(delivery\\_id, extra\\_type)", "One kind of extra on a ball"),
    ("wickets", "(delivery\\_id, player\\_out\\_id)", "A player dismissed on a ball"),
]
rows = []
for name, key, what in SCHEMA:
    n = one(f"SELECT COUNT(*) FROM {name.replace(chr(92), '')}")
    rows.append(rf"\texttt{{{name}}} & \texttt{{{key}}} & {what} & {n:,} \\")
write_rows("table_schema.tex", rows)

# joins per query (appendix)
src = (ROOT / "queries.py").read_text()
PURPOSE = {
    "Q1_PHASE_GAPS": "CSK vs rest by phase", "Q1_OVER_GAPS": "CSK vs rest by over",
    "Q1B_MIDDLE_BY_TYPE": "Overs 7--15 by bowling type", "Q1B_CSK_VS_SPIN": "CSK batters vs spin",
    "Q2_DEATH_BATTERS": "Death-over batters", "Q3_POWERPLAY_BOWLERS": "Powerplay bowler ranks",
    "Q4_DEPENDENCE": "Top-two share by team", "Q4_WITH_WITHOUT": "Win \\% with/without",
    "Q5_CHEPAUK": "Chepauk, CSK vs visitors", "Q5_VENUE_SPIN": "Grounds: pace and spin",
    "Q5_BEST_VS_TYPE": "Best batters vs a type"}
rows, with_join = [], 0
for m in re.finditer(r"^(Q[0-9A-Z_]*) = f?\"\"\"(.*?)\"\"\"", src, re.S | re.M):
    name, body = m.group(1), m.group(2)
    joins = len(re.findall(r"\bJOIN\b", body))
    with_join += joins > 0
    windows = "yes" if " OVER (" in body else ""
    rows.append(rf"\texttt{{{tex(name)}}} & {PURPOSE[name]} & {joins} & {windows} \\")
write_rows("table_queries.tex", rows)
macro("nQueries", str(len(rows)))
macro("nQueriesJoin", str(with_join))
con.close()

# ------------------------------------------------------------------ pandas corroboration
cmp_ = pd.read_csv(ROOT / "results" / "pandas_vs_sql.csv")
macro("nComparisons", str(len(cmp_)))
macro("nCompMatch", str(int((cmp_.result == "match").sum())))
macro("nCompRows", f"{int(cmp_.rows.sum()):,}")
groups = cmp_.assign(q=cmp_.comparison.str.extract(r"^(Q\d)")[0]).groupby("q")
tabs = pd.read_csv(ROOT / "results" / "pandas_vs_sql_tables.csv")
rows = [f"The 12 tables & {len(tabs)} & {int(tabs.rows.sum()):,} & {int((tabs.result == 'match').sum())} of {len(tabs)} \\\\",
        r"\midrule"]
rows += [f"{k} answers & {len(g)} & {int(g.rows.sum()):,} & {int((g.result == 'match').sum())} of {len(g)} \\\\"
         for k, g in groups]
write_rows("table_pandas.tex", rows)
macro("nTablesMatch", str(int((tabs.result == "match").sum())))
macro("nTableRows", f"{int(tabs.rows.sum()):,}")
met = pd.read_csv(ROOT / "results" / "sql_vs_pandas_metrics.csv").set_index("metric").value
for k, name in [("round_results", "roundResults"), ("round_values", "roundValues"),
                ("rank_avg_results", "rankAvgResults"), ("rank_avg_values", "rankAvgValues"),
                ("plain_merge_linked", "plainMergeLinked"), ("scorecards", "nScorecards"),
                ("float_extras_columns", "floatExtrasCols"), ("round_example_sql", "roundExSql"),
                ("round_example_pandas", "roundExPandas"), ("sql_seconds", "sqlSeconds"),
                ("pandas_seconds", "pandasSeconds"), ("pandas_setup_seconds", "pandasSetupSeconds")]:
    macro(name, tex(met[k]))
macro("roundExColumn", tex(met["round_example_column"]))
macro("roundExLabel", tex(met["round_example_label"]))
macro("nFdChecks", str(len(__import__("build_database").CHECKS_1NF)))
macro("nNormalizeLines", str(sum(1 for x in open(ROOT / "data" / "normalize.sql")
                                 if x.strip() and not x.strip().startswith("--"))))

# ------------------------------------------------------------------ Q1 phase gaps
g = q.run(q.Q1_PHASE_GAPS)
rows = []
for season in ["2024", "2025", "2026", ALL]:
    d = g[g.season == season].set_index("phase_name")
    label = season.replace("-", "--")
    for i, ph in enumerate(["Powerplay", "Middle", "Death"]):
        r = d.loc[ph]
        lead = rf"\multirow{{3}}{{*}}{{{label}}}" if i == 0 else ""
        rows.append(f"{lead} & {ph} & {num(r.csk_bat_rr)} & {num(r.league_bat_rr)} & {num(r.bat_gap, sign=True)} & "
                    f"{num(r.csk_bowl_econ)} & {num(r.league_bowl_econ)} & {num(r.bowl_gap, sign=True)} \\\\")
    rows.append(r"\midrule" if season != ALL else "")
write_rows("table_phase_gaps.tex", rows)

pooled = g[g.season == ALL].set_index("phase_name")
for ph, key in [("Powerplay", "Pp"), ("Middle", "Mid"), ("Death", "Death")]:
    macro(f"batGap{key}", num(pooled.loc[ph].bat_gap, sign=True))
    macro(f"bowlGap{key}", num(pooled.loc[ph].bowl_gap, sign=True))
    macro(f"batGapAbs{key}", num(abs(pooled.loc[ph].bat_gap)))
macro("cskBatRrMid", num(pooled.loc["Middle"].csk_bat_rr))
macro("lgBatRrMid", num(pooled.loc["Middle"].league_bat_rr))
macro("runsPerInningsMid", f"{abs(pooled.loc['Middle'].bat_gap) * 9:.0f}")   # nine overs in the middle phase
by_season = g[g.season != ALL]
macro("batGapSmallestTwentyFive", num(by_season[by_season.season == "2025"].bat_gap.max(), sign=True))
d26 = g[g.season == "2026"].set_index("phase_name")
macro("bowlGapDeathTwentySix", num(d26.loc["Death"].bowl_gap, sign=True))
death_neg = int((by_season[by_season.phase_name == "Death"].bat_gap < 0).sum())
macro("deathNegSeasons", str(death_neg))

ov = q.run(q.Q1_OVER_GAPS)
ov["gap"] = ov.csk_rr - ov.league_rr
worst = ov.loc[ov.gap.idxmin()]
macro("oversBehind", str(int((ov.gap < 0).sum())))
macro("oversAhead", str(int((ov.gap > 0).sum())))
macro("worstOver", str(int(worst.over_no)))
macro("worstOverCsk", num(worst.csk_rr))
macro("worstOverLg", num(worst.league_rr))
macro("overTwentyGap", num(ov.set_index("over_no").loc[20].gap, sign=True))

# ------------------------------------------------------------------ Q1b middle overs, pace and spin
mt = q.run(q.Q1B_MIDDLE_BY_TYPE).set_index(["batters", "bowler_type"])
for bt in ("spin", "pace"):
    B = bt.capitalize()
    macro(f"midSr{B}Csk", num(mt.loc[("CSK", bt)].strike_rate, 1))
    macro(f"midSr{B}Lg", num(mt.loc[("Rest of league", bt)].strike_rate, 1))
    macro(f"midGap{B}", num(mt.loc[("CSK", bt)].strike_rate - mt.loc[("Rest of league", bt)].strike_rate, 1,
                            sign=True))
    macro(f"midBdry{B}Csk", num(mt.loc[("CSK", bt)].boundary_pct, 1))
    macro(f"midBdry{B}Lg", num(mt.loc[("Rest of league", bt)].boundary_pct, 1))
    macro(f"midBpo{B}Csk", num(mt.loc[("CSK", bt)].balls_per_out, 1))
    macro(f"midBpo{B}Lg", num(mt.loc[("Rest of league", bt)].balls_per_out, 1))
macro("midSpinBallsCsk", f"{int(mt.loc[('CSK', 'spin')].balls):,}")
macro("midGapSpinAbs", f"{abs(mt.loc[('CSK', 'spin')].strike_rate - mt.loc[('Rest of league', 'spin')].strike_rate):.0f}")
for season, key in [("2024", "TwentyFour"), ("2025", "TwentyFive"), ("2026", "TwentySix")]:
    m = q.run(q.Q1B_MIDDLE_BY_TYPE, season=season).set_index(["batters", "bowler_type"]).strike_rate
    macro(f"midGapSpin{key}", num(m[("CSK", "spin")] - m[("Rest of league", "spin")], 1, sign=True))

csk = q.run(q.Q1B_CSK_VS_SPIN, min_balls=60)
write_rows("table_csk_spin.tex", [
    f"{tex(r.batter)} & {int(r.balls)} & {num(r.strike_rate, 1)} & {num(r.sr_vs_league, 1, sign=True)} \\\\"
    for r in csk.itertuples()])
macro("nCskSpinBatters", str(len(csk)))
macro("nCskSpinFaster", str(int((csk.sr_vs_league > 0).sum())))

best = q.run(q.Q5_BEST_VS_TYPE, bowl_type="spin", phase="Middle", min_balls=60)
best = best[best.gets_out_less == 1]
targets = best[best.team != "CSK"].head(6)
write_rows("table_spin_targets.tex", [
    f"{tex(r.batter)} & {tex(r.team)} & {int(r.balls)} & {num(r.strike_rate, 1)} & "
    f"{'--' if pd.isna(r.balls_per_out) else num(r.balls_per_out, 1)} \\\\" for r in targets.itertuples()])
macro("midLgBpo", num(best.league_balls_per_out.iloc[0], 1))
macro("midLgSr", num(best.league_sr.iloc[0], 1))
macro("spinPoolSize", str(len(best)))

# ------------------------------------------------------------------ Q2 death-over finishers
d2 = q.run(q.Q2_DEATH_BATTERS, min_balls=60)
d2g = d2[d2.gets_out_less == 1].reset_index(drop=True)
rows = [f"{i + 1} & {tex(r.batter)} & {tex(r.team)} & {int(r.balls)} & {num(r.strike_rate, 1)} & "
        f"{'--' if pd.isna(r.balls_per_out) else num(r.balls_per_out, 1)} \\\\" for i, r in d2g.head(5).iterrows()]
ci = d2g.index[d2g.team == "CSK"]
r = d2g.loc[ci[0]]
rows += [r"\midrule", f"{ci[0] + 1} & {tex(r.batter)} & {tex(r.team)} & {int(r.balls)} & {num(r.strike_rate, 1)} & "
         f"{'--' if pd.isna(r.balls_per_out) else num(r.balls_per_out, 1)} \\\\"]
write_rows("table_death.tex", rows)
macro("deathCskBest", tex(r.batter))
macro("deathCskBestRank", A.ordinal(int(ci[0]) + 1))
macro("deathCskBestSr", num(r.strike_rate, 1))
macro("deathPool", str(len(d2g)))
macro("deathLgSr", num(d2.league_sr.iloc[0], 1))
macro("deathLgBpo", num(d2.league_balls_per_out.iloc[0], 1))
macro("deathTop", tex(d2g.iloc[0].batter))
macro("deathTopSr", num(d2g.iloc[0].strike_rate, 1))
karthik = d2g[d2g.batter == "Dinesh Karthik"]
macro("karthikRank", A.ordinal(int(karthik.index[0]) + 1) if len(karthik) else "--")

# ------------------------------------------------------------------ Q3 powerplay bowlers
p3 = q.run(q.Q3_POWERPLAY_BOWLERS, min_balls=120).reset_index(drop=True)
rows = [f"{i + 1} & {tex(r.bowler)} & {tex(r.team)} & {int(r.wkts)} & {num(r.economy)} & {num(r.dot_pct, 1)} \\\\"
        for i, r in p3.head(5).iterrows()]
cj = p3.index[p3.team == "CSK"]
r = p3.loc[cj[0]]
rows += [r"\midrule", f"{cj[0] + 1} & {tex(r.bowler)} & {tex(r.team)} & {int(r.wkts)} & {num(r.economy)} & "
         f"{num(r.dot_pct, 1)} \\\\"]
write_rows("table_powerplay.tex", rows)
macro("ppPool", str(len(p3)))
macro("ppTop", tex(p3.iloc[0].bowler))
macro("ppTopEcon", num(p3.iloc[0].economy))
macro("ppTopWkts", str(int(p3.iloc[0].wkts)))
macro("ppCskBest", tex(r.bowler))
macro("ppCskBestRank", A.ordinal(int(cj[0]) + 1))
macro("ppCskBestEcon", num(r.economy))
macro("ppCskBestWkts", str(int(r.wkts)))

# ------------------------------------------------------------------ Q4 dependence
dep = q.run(q.Q4_DEPENDENCE)
for what, k in [("wickets", "wk"), ("runs", "rn")]:
    x = dep[dep.what == what].copy()
    x["who"] = x.team.where(x.team == "CSK", "rest")
    s = x.groupby(["year", "phase_name", "who"]).top2_share.mean().unstack("who")
    macro(f"{k}HigherCount", str(int((s.CSK > s.rest).sum())))
    macro(f"{k}LowerCount", str(int((s.CSK < s.rest).sum())))
    for (yr, ph), row in s.iterrows():
        key = f"{k}Share{{}}{ {'Powerplay': 'Pp', 'Middle': 'Mid', 'Death': 'Death'}[ph] }{YEAR_WORD[yr]}"
        macro(key.format("Csk"), num(row.CSK, 0))
        macro(key.format("Avg"), num(row.rest, 0))

ww = A.with_without_table()
big = ww[ww.missed >= A.SMALL_SAMPLE]


def rng(x):
    return tex(x.replace("%", "")).replace("-", "--")


write_rows("table_with_without.tex", [
    f"{tex(r.player)} & {int(r.played)} & {num(r.win_pct_with, 0)} & {rng(r.range_with)} & {int(r.missed)} & "
    f"{num(r.win_pct_without, 0)} & {rng(r.range_without)} \\\\" for r in big.itertuples()])
macro("wwTested", str(len(big)))
macro("wwClear", str(int((big.verdict != "no clear difference").sum())))
macro("wwSmall", str(int(((ww.missed > 0) & (ww.missed < A.SMALL_SAMPLE)).sum())))
macro("wwNever", str(int((ww.missed == 0).sum())))
macro("smallSample", str(A.SMALL_SAMPLE))

# ------------------------------------------------------------------ Q5 Chepauk
ch = q.run(q.Q5_CHEPAUK).set_index(["batters", "bowler_type"])
for who, k in [("CSK batters", "Csk"), ("Visiting batters", "Vis")]:
    for bt in ("pace", "spin"):
        macro(f"chep{k}{bt.capitalize()}", num(ch.loc[(who, bt)].strike_rate, 1))
vs = q.run(q.Q5_VENUE_SPIN)
by_rr = vs.sort_values("run_rate").reset_index(drop=True)
is_chep = by_rr.venue.str.startswith("MA Chidambaram")
chep = by_rr[is_chep].iloc[0]
macro("chepRr", num(chep.run_rate))
macro("chepRrRank", A.ordinal(int(by_rr.index[is_chep][0]) + 1))
macro("chepSpinPct", num(chep.spin_overs_pct, 1))
macro("nGrounds", str(len(vs)))
macro("highRrGround", tex(by_rr.iloc[-1].city))
macro("highRr", num(by_rr.iloc[-1].run_rate))
by_spin = vs.sort_values("spin_overs_pct", ascending=False).reset_index(drop=True)
macro("spinPctMax", num(by_spin.iloc[0].spin_overs_pct, 1))
macro("spinPctMaxGround", tex(by_spin.iloc[0].city))
macro("chepSpinRank", A.ordinal(int(by_spin.index[by_spin.venue.str.startswith("MA Chidambaram")][0]) + 1))

# ------------------------------------------------------------------ write the macros
lines = ["% generated by report/make_report_assets.py - do not edit by hand"]
lines += [f"\\newcommand{{\\{k}}}{{{v}}}" for k, v in MACROS.items()]
(GEN / "numbers.tex").write_text("\n".join(lines) + "\n")

# the dashboard screenshot is a committed image (report/figures/fig_dashboard.png); nothing to build
for old in ("fig_middle_spin.pdf", "fig_over_gaps.pdf", "fig_phase_gaps.pdf", "fig_spin_pool.pdf",
            "fig_wicket_dependence.pdf"):
    if (FIG / old).exists():
        (FIG / old).unlink()                                         # figures from an earlier version
for png in FIG.glob("fig[0-9]*.png"):
    png.unlink()                                                     # the report uses the PDF versions
print(f"{len(MACROS)} numbers, {len(list(GEN.glob('table_*.tex')))} tables, "
      f"{len(list(FIG.glob('fig[0-9]*.pdf')))} figures")
