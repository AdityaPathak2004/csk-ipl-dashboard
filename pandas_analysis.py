# Answers every question a second time with pandas instead of SQL, on the same tables, and checks that each
# pandas result matches the SQL result row for row.
#
#   python pandas_analysis.py
#
# The SQL versions are in queries.py. Here the base tables are read from data/ipl.db as they are, and every
# join is done with pandas merge, including the ball-level table that the SQL view v_balls provides.
# Writes results/pandas_vs_sql.csv, one row per comparison, and exits with an error if any result differs.

import math
import os
import sys
from decimal import ROUND_HALF_UP, Decimal

import numpy as np
import pandas as pd

import queries as q

HERE = os.path.dirname(os.path.abspath(__file__))
SEASONS = ["2024", "2025", "2026", q.ALL_SEASONS]
NOT_BOWLER_WKT = ["run out", "retired hurt", "retired out", "obstructing the field"]


def sql_round(x, digits):
    """ROUND() as SQLite does it: on the exact stored value, with exact halves going away from zero.
    (Python's round() sends halves to the even digit, so 0.125 would become 0.12 instead of 0.13.)"""
    step = Decimal(1).scaleb(-digits)

    def one(v):
        if v is None or (isinstance(v, float) and math.isnan(v)):
            return np.nan
        return float(Decimal(float(v)).quantize(step, rounding=ROUND_HALF_UP))
    if isinstance(x, pd.Series):
        return x.map(one).astype(float)
    return one(x)


# ------------------------------------------------------------------------------------------- the same tables
def load_tables():
    con = q.get_con()
    names = ["seasons", "teams", "venues", "phases", "bowling_styles", "players", "matches", "lineups", "innings",
             "deliveries", "delivery_extras", "wickets"]
    tables = {n: pd.read_sql_query(f"SELECT * FROM {n}", con) for n in names}
    con.close()
    return tables


def build_balls(t):
    """pandas version of the SQL view v_balls: one row per delivery with everything the questions need."""
    x = t["delivery_extras"].copy()
    x["bowler_extras"] = np.where(x.extra_type.isin(["wides", "noballs"]), x.runs, 0)
    x["is_wide"] = (x.extra_type == "wides").astype(int)
    x["is_noball"] = (x.extra_type == "noballs").astype(int)
    x = x.groupby("delivery_id", as_index=False).agg(extra_runs=("runs", "sum"), bowler_extras=("bowler_extras", "sum"),
                                                     is_wide=("is_wide", "max"), is_noball=("is_noball", "max"))

    b = (t["deliveries"]
         .merge(t["innings"], on="innings_id")
         .merge(t["matches"][["match_id", "season_id", "venue_id"]], on="match_id")
         .merge(t["seasons"][["season_id", "year"]], on="season_id")
         .merge(t["players"][["player_id", "bowling_style_id"]].rename(columns={"player_id": "bowler_id"}),
                on="bowler_id")
         .merge(t["bowling_styles"][["bowling_style_id", "pace_or_spin"]], on="bowling_style_id", how="left")
         .merge(x, on="delivery_id", how="left")
         .merge(t["wickets"].rename(columns={"kind": "wicket_kind"}), on="delivery_id", how="left"))
    # phase: the phases row whose over range contains the ball's over
    ph = t["phases"]
    b["phase_id"] = np.select([b.over_no.between(r.first_over, r.last_over) for r in ph.itertuples()],
                              ph.phase_id.tolist())
    b = b.merge(ph[["phase_id", "phase_name"]], on="phase_id")
    for c in ("extra_runs", "bowler_extras", "is_wide", "is_noball"):
        b[c] = b[c].fillna(0).astype(int)
    b["bowler_type"] = b.pace_or_spin
    b["is_wicket"] = b.wicket_kind.notna().astype(int)
    b["total_runs"] = b.batter_runs + b.extra_runs
    b["legal"] = ((b.is_wide == 0) & (b.is_noball == 0)).astype(int)
    b["faced"] = (b.is_wide == 0).astype(int)
    b["bowler_runs"] = b.batter_runs + b.bowler_extras
    b["bowler_wkt"] = (b.wicket_kind.notna() & ~b.wicket_kind.isin(NOT_BOWLER_WKT)).astype(int)
    b["batter_out"] = ((b.is_wicket == 1) & (b.wicket_kind != "retired hurt")).astype(int)
    b["dot"] = ((b.faced == 1) & (b.batter_runs == 0)).astype(int)
    b["boundary"] = b.batter_runs.isin([4, 6]).astype(int)
    return b


def latest_team(t):
    """pandas version of v_latest_team: each player's team in his most recent match."""
    lt = (t["lineups"].merge(t["matches"][["match_id", "match_date"]], on="match_id")
          .merge(t["teams"][["team_id", "short_name"]], on="team_id")
          .sort_values(["player_id", "match_date"]))
    return lt.groupby("player_id", as_index=False).last()[["player_id", "short_name"]] \
             .rename(columns={"short_name": "latest_team"})


def csk_id(t):
    return int(t["teams"].loc[t["teams"].short_name == "CSK", "team_id"].iloc[0])


def in_season(b, season):
    return b if season == q.ALL_SEASONS else b[b.year.astype(str) == season]


def names(t, col="full_name"):
    return t["players"][["player_id", col, "batting_hand"]]


# ------------------------------------------------------------------------------------------- Q1
def q1_phase_gaps(b, t):
    csk = csk_id(t)
    both = pd.concat([b.assign(season=b.year.astype(str)), b.assign(season=q.ALL_SEASONS)])

    def side_rates(team_col, rate_name):
        g = both.assign(side=np.where(both[team_col] == csk, "csk", "rest")) \
                .groupby(["season", "phase_id", "phase_name", "side"], as_index=False) \
                .agg(runs=("total_runs", "sum"), legal=("legal", "sum"), outs=("batter_out", "sum"),
                     inns=("innings_id", "nunique"))
        g[rate_name] = g.runs * 6.0 / g.legal
        g["wkts_per_inns"] = g.outs * 1.0 / g.inns
        return g

    bat, bowl = side_rates("batting_team_id", "run_rate"), side_rates("bowling_team_id", "econ")
    c = bat[bat.side == "csk"]
    out = (c.merge(bat[bat.side == "rest"], on=["season", "phase_id", "phase_name"], suffixes=("", "_r"))
            .merge(bowl[bowl.side == "csk"][["season", "phase_id", "econ", "wkts_per_inns"]],
                   on=["season", "phase_id"], suffixes=("", "_cb"))
            .merge(bowl[bowl.side == "rest"][["season", "phase_id", "econ", "wkts_per_inns"]],
                   on=["season", "phase_id"], suffixes=("", "_rb")))
    res = pd.DataFrame({
        "season": out.season, "phase_id": out.phase_id, "phase_name": out.phase_name,
        "csk_bat_rr": sql_round(out.run_rate, 2), "league_bat_rr": sql_round(out.run_rate_r, 2),
        "bat_gap": sql_round(out.run_rate - out.run_rate_r, 2),
        "csk_wkts_lost": sql_round(out.wkts_per_inns, 2), "league_wkts_lost": sql_round(out.wkts_per_inns_r, 2),
        "csk_bowl_econ": sql_round(out.econ, 2), "league_bowl_econ": sql_round(out.econ_rb, 2),
        "bowl_gap": sql_round(out.econ_rb - out.econ, 2),
        "csk_wkts_taken": sql_round(out.wkts_per_inns_cb, 2), "league_wkts_taken": sql_round(out.wkts_per_inns_rb, 2),
        "total_gap": sql_round((out.run_rate - out.run_rate_r) + (out.econ_rb - out.econ), 2)})
    return res.sort_values(["season", "phase_id"], kind="mergesort").reset_index(drop=True)


def q1_over_gaps(b, t):
    csk = csk_id(t)
    b = b.assign(side=np.where(b.batting_team_id == csk, "csk", "rest"))
    g = b.groupby(["over_no", "side"], as_index=False).agg(runs=("total_runs", "sum"), legal=("legal", "sum"))
    g["rr"] = g.runs * 6.0 / g.legal
    w = g.pivot(index="over_no", columns="side", values="rr").reset_index()
    ph = b.groupby("over_no", as_index=False).phase_name.first()
    res = w.merge(ph, on="over_no")
    return pd.DataFrame({"over_no": res.over_no, "phase_name": res.phase_name,
                         "csk_rr": sql_round(res.csk, 2), "league_rr": sql_round(res.rest, 2)})


# ------------------------------------------------------------------------------------------- Q1b
def batting_summary(df, group):
    g = df.groupby(group, as_index=False).agg(balls=("faced", "sum"), runs=("batter_runs", "sum"),
                                              outs=("batter_out", "sum"), dots=("dot", "sum"),
                                              boundaries=("boundary", "sum"))
    g["strike_rate"] = sql_round(g.runs * 100.0 / g.balls, 1)
    g["balls_per_out"] = sql_round(g.balls * 1.0 / g.outs.replace(0, np.nan), 1)
    g["dot_pct"] = sql_round(100.0 * g.dots / g.balls, 1)
    g["boundary_pct"] = sql_round(100.0 * g.boundaries / g.balls, 1)
    return g


def q1b_middle_by_type(b, t, season):
    csk = csk_id(t)
    m = in_season(b, season)
    m = m[(m.phase_name == "Middle") & m.bowler_type.notna()]
    m = m.assign(batters=np.where(m.batting_team_id == csk, "CSK", "Rest of league"))
    g = batting_summary(m, ["batters", "bowler_type"])
    g = g.sort_values(["bowler_type", "batters"], kind="mergesort").reset_index(drop=True)
    return g[["batters", "bowler_type", "balls", "runs", "outs", "strike_rate", "balls_per_out", "dot_pct",
              "boundary_pct"]]


def player_outs(df):
    """dismissals per player, counted against the player who was out (not always the striker)"""
    return df[df.batter_out == 1].groupby("player_out_id").size().rename("outs").reset_index() \
             .rename(columns={"player_out_id": "player_id"})


def per_batter(df):
    g = df.groupby("batter_id", as_index=False).agg(balls=("faced", "sum"), runs=("batter_runs", "sum"),
                                                    dots=("dot", "sum"), boundaries=("boundary", "sum"))
    g = g.rename(columns={"batter_id": "player_id"}).merge(player_outs(df), on="player_id", how="left")
    return g


def q1b_csk_vs_spin(b, t, season, min_balls):
    csk = csk_id(t)
    m = in_season(b, season)
    m = m[(m.phase_name == "Middle") & (m.bowler_type == "spin")]
    rest = m[m.batting_team_id != csk]
    lg_sr = rest.batter_runs.sum() * 100.0 / rest.faced.sum()
    g = per_batter(m[m.batting_team_id == csk]).merge(names(t), on="player_id")
    g = g[g.balls >= min_balls]
    res = pd.DataFrame({
        "batter": g.full_name, "batting_hand": g.batting_hand, "balls": g.balls, "runs": g.runs,
        "outs": g.outs.fillna(0).astype(int), "strike_rate": sql_round(g.runs * 100.0 / g.balls, 1),
        "sr_vs_league": sql_round(g.runs * 100.0 / g.balls - lg_sr, 1),
        "balls_per_out": sql_round(g.balls * 1.0 / g.outs, 1), "dot_pct": sql_round(g.dots * 100.0 / g.balls, 1),
        "boundary_pct": sql_round(g.boundaries * 100.0 / g.balls, 1)})
    return res.sort_values(["balls", "batter"], ascending=[False, True], kind="mergesort").reset_index(drop=True)


# ------------------------------------------------------------------------------------------- Q2 and Q5b
def batters_vs_league(df, t, min_balls, with_average):
    lg_bpo = df.faced.sum() * 1.0 / df.batter_out.sum()
    lg_sr = df.batter_runs.sum() * 100.0 / df.faced.sum()
    g = per_batter(df).merge(names(t), on="player_id").merge(latest_team(t), on="player_id", how="left")
    g = g[g.balls >= min_balls]
    cols = {"batter": g.full_name, "team": g.latest_team, "batting_hand": g.batting_hand}
    if with_average:
        cols.update({"balls": g.balls, "runs": g.runs})
    else:
        cols.update({"runs": g.runs, "balls": g.balls})
    cols["outs"] = g.outs.fillna(0).astype(int)
    cols["strike_rate"] = sql_round(g.runs * 100.0 / g.balls, 1)
    if with_average:
        cols["average"] = sql_round(g.runs * 1.0 / g.outs, 1)
    cols["balls_per_out"] = sql_round(g.balls * 1.0 / g.outs, 1)
    if with_average:
        cols["dot_pct"] = sql_round(g.dots * 100.0 / g.balls, 1)
        cols["boundary_pct"] = sql_round(g.boundaries * 100.0 / g.balls, 1)
    else:
        cols["boundary_pct"] = sql_round(g.boundaries * 100.0 / g.balls, 1)
        cols["dot_pct"] = sql_round(g.dots * 100.0 / g.balls, 1)
    cols["league_sr"] = sql_round(lg_sr, 1)
    cols["league_balls_per_out"] = sql_round(lg_bpo, 1)
    cols["gets_out_less"] = (g.outs.isna() | (g.balls * 1.0 / g.outs >= lg_bpo)).astype(int)
    res = pd.DataFrame(cols)
    return res.sort_values(["strike_rate", "batter"], ascending=[False, True], kind="mergesort").reset_index(drop=True)


def q2_death_batters(b, t, season, min_balls):
    d = in_season(b, season)
    return batters_vs_league(d[d.phase_name == "Death"], t, min_balls, with_average=False)


def q5_best_vs_type(b, t, bowl_type, season, min_balls, phase="All"):
    x = in_season(b, season)
    x = x[(x.bowler_type == bowl_type) & ((phase == "All") | (x.phase_name == phase))]
    return batters_vs_league(x, t, min_balls, with_average=True)


# ------------------------------------------------------------------------------------------- Q3
def q3_powerplay_bowlers(b, t, season, min_balls):
    pp = in_season(b, season)
    pp = pp[pp.phase_name == "Powerplay"]
    pp = pp.assign(bowl_dot=((pp.legal == 1) & (pp.bowler_runs == 0)).astype(int))
    g = pp.groupby("bowler_id", as_index=False).agg(balls=("legal", "sum"), runs=("bowler_runs", "sum"),
                                                    wkts=("bowler_wkt", "sum"), dots=("bowl_dot", "sum"),
                                                    matches=("match_id", "nunique"))
    g = g[g.balls >= min_balls].copy()
    g["econ"] = g.runs * 6.0 / g.balls
    g["dot_pct"] = g.dots * 100.0 / g.balls
    g["wkts_per_4ov"] = g.wkts * 24.0 / g.balls
    g["econ_rank"] = g.econ.rank(method="min", ascending=True).astype(int)
    g["dot_rank"] = g.dot_pct.rank(method="min", ascending=False).astype(int)
    g["wkt_rank"] = g.wkts_per_4ov.rank(method="min", ascending=False).astype(int)
    g = (g.rename(columns={"bowler_id": "player_id"})
          .merge(t["players"][["player_id", "full_name", "bowling_style_id"]], on="player_id")
          .merge(t["bowling_styles"], on="bowling_style_id", how="left")
          .merge(latest_team(t), on="player_id", how="left"))
    res = pd.DataFrame({
        "bowler": g.full_name, "team": g.latest_team, "style": g.style_name, "pace_or_spin": g.pace_or_spin,
        "matches": g.matches, "overs": sql_round(g.balls / 6.0, 1), "runs": g.runs, "wkts": g.wkts,
        "economy": sql_round(g.econ, 2), "dot_pct": sql_round(g.dot_pct, 1),
        "wkts_per_4_overs": sql_round(g.wkts_per_4ov, 2), "balls_per_wkt": sql_round(g.balls * 1.0 / g.wkts.replace(0, np.nan), 1),
        "econ_rank": g.econ_rank, "dot_rank": g.dot_rank, "wkt_rank": g.wkt_rank,
        "overall_rank": sql_round((g.econ_rank + g.dot_rank + g.wkt_rank) / 3.0, 1)})
    return res.sort_values(["overall_rank", "economy", "bowler"], kind="mergesort").reset_index(drop=True)


# ------------------------------------------------------------------------------------------- Q4
def top_two(df, keys, t):
    """rank players inside each group by amount (ties to the first name A-Z), like ROW_NUMBER() in the SQL"""
    df = df.merge(t["players"][["player_id", "full_name"]], on="player_id")
    df = df.sort_values(keys + ["amount", "full_name"], ascending=[True] * len(keys) + [False, True],
                        kind="mergesort")
    df["rn"] = df.groupby(keys).cumcount() + 1
    return df


def q4_dependence(b, t):
    bat = b.groupby(["year", "batting_team_id", "phase_id", "phase_name", "batter_id"], as_index=False) \
           .batter_runs.sum().rename(columns={"batting_team_id": "team_id", "batter_id": "player_id",
                                              "batter_runs": "amount"}).assign(what="runs")
    bowl = b.groupby(["year", "bowling_team_id", "phase_id", "phase_name", "bowler_id"], as_index=False) \
            .bowler_wkt.sum().rename(columns={"bowling_team_id": "team_id", "bowler_id": "player_id",
                                              "bowler_wkt": "amount"}).assign(what="wickets")
    keys = ["what", "year", "team_id", "phase_id"]
    r = top_two(pd.concat([bat, bowl]), keys, t)
    agg = r.groupby(keys, as_index=False).agg(phase_name=("phase_name", "first"), team_total=("amount", "sum"))
    top1 = r[r.rn == 1][keys + ["full_name", "amount"]].rename(columns={"full_name": "top1", "amount": "a1"})
    top2 = r[r.rn == 2][keys + ["full_name", "amount"]].rename(columns={"full_name": "top2", "amount": "a2"})
    out = (agg.merge(top1, on=keys, how="left").merge(top2, on=keys, how="left")
              .merge(t["teams"][["team_id", "short_name"]], on="team_id"))
    out["a2"] = out.a2.fillna(0)
    res = pd.DataFrame({"what": out.what, "year": out.year, "team": out.short_name, "phase_id": out.phase_id,
                        "phase_name": out.phase_name, "top1": out.top1, "top2": out.top2,
                        "top1_share": sql_round(100.0 * out.a1 / out.team_total, 1),
                        "top2_share": sql_round(100.0 * (out.a1 + out.a2) / out.team_total, 1),
                        "team_total": out.team_total})
    return res.sort_values(["what", "year", "team", "phase_id"], kind="mergesort").reset_index(drop=True)


def q4_with_without(b, t):
    csk = csk_id(t)
    m = t["matches"]
    cm = m[((m.team1_id == csk) | (m.team2_id == csk)) & m.winner_id.notna() & m.cricsheet_id.notna()]
    cm = cm[["match_id", "season_id", "winner_id"]]
    bat = b[b.batting_team_id == csk].groupby(["year", "phase_id", "batter_id"], as_index=False).batter_runs.sum() \
        .rename(columns={"batter_id": "player_id", "batter_runs": "amount"})
    bowl = b[b.bowling_team_id == csk].groupby(["year", "phase_id", "bowler_id"], as_index=False).bowler_wkt.sum() \
        .rename(columns={"bowler_id": "player_id", "bowler_wkt": "amount"})
    keys = ["year", "phase_id"]
    key_raw = pd.concat([top_two(bat, keys, t).query("rn <= 2").assign(role="batter"),
                         top_two(bowl, keys, t).query("rn <= 2").assign(role="bowler")])
    key_raw = key_raw[["player_id", "role"]].drop_duplicates().sort_values(["player_id", "role"])
    key_players = key_raw.groupby("player_id", as_index=False).role.agg(" + ".join)
    csk_lineups = t["lineups"][t["lineups"].team_id == csk]
    player_seasons = csk_lineups.merge(cm, on="match_id")[["player_id", "season_id"]].drop_duplicates()
    grid = key_players.merge(player_seasons, on="player_id").merge(cm, on="season_id")
    grid["csk_won"] = (grid.winner_id == csk).astype(int)
    played = csk_lineups[["match_id", "player_id"]].assign(played=1)
    grid = grid.merge(played, on=["match_id", "player_id"], how="left")
    grid["played"] = grid.played.fillna(0).astype(int)
    grid["won_with"] = grid.played * grid.csk_won
    grid["missed"] = 1 - grid.played
    grid["won_without"] = grid.missed * grid.csk_won
    g = grid.groupby("player_id", as_index=False).agg(role=("role", "max"), played=("played", "sum"),
                                                      won_with=("won_with", "sum"), missed=("missed", "sum"),
                                                      won_without=("won_without", "sum"))
    g = g.merge(t["players"][["player_id", "full_name"]], on="player_id")
    res = pd.DataFrame({
        "player": g.full_name, "role": g.role, "played": g.played, "won_with": g.won_with,
        "win_pct_with": sql_round(100.0 * g.won_with / g.played.replace(0, np.nan), 1),
        "missed": g.missed, "won_without": g.won_without,
        "win_pct_without": sql_round(100.0 * g.won_without / g.missed.replace(0, np.nan), 1)})
    return res.sort_values(["played", "player"], ascending=[False, True], kind="mergesort").reset_index(drop=True)


# ------------------------------------------------------------------------------------------- Q5
def q5_chepauk(b, t):
    csk = csk_id(t)
    v = t["venues"]
    chep = v[v.name.str.startswith("MA Chidambaram")].venue_id
    c = b[b.venue_id.isin(chep) & b.bowler_type.notna()]
    c = c.assign(batters=np.where(c.batting_team_id == csk, "CSK batters", "Visiting batters"))
    g = batting_summary(c, ["batters", "bowler_type"])
    g = g.sort_values(["bowler_type", "batters"], kind="mergesort").reset_index(drop=True)
    return g[["batters", "bowler_type", "balls", "runs", "outs", "strike_rate", "balls_per_out", "dot_pct",
              "boundary_pct"]]


def q5_venue_spin(b, t):
    b = b.assign(spin_legal=np.where(b.bowler_type == "spin", b.legal, 0),
                 spin_runs=np.where(b.bowler_type == "spin", b.batter_runs, 0),
                 spin_faced=np.where(b.bowler_type == "spin", b.faced, 0),
                 pace_runs=np.where(b.bowler_type == "pace", b.batter_runs, 0),
                 pace_faced=np.where(b.bowler_type == "pace", b.faced, 0))
    g = b.groupby("venue_id", as_index=False).agg(
        matches=("match_id", "nunique"), legal=("legal", "sum"), spin_legal=("spin_legal", "sum"),
        runs=("total_runs", "sum"), spin_runs=("spin_runs", "sum"), spin_faced=("spin_faced", "sum"),
        pace_runs=("pace_runs", "sum"), pace_faced=("pace_faced", "sum"))
    g = g.merge(t["venues"], on="venue_id")
    g = g[g.matches >= 5]
    res = pd.DataFrame({"venue": g.name, "city": g.city, "matches": g.matches,
                        "spin_overs_pct": sql_round(100.0 * g.spin_legal / g.legal, 1),
                        "run_rate": sql_round(g.runs * 6.0 / g.legal, 2),
                        "sr_vs_spin": sql_round(g.spin_runs * 100.0 / g.spin_faced, 1),
                        "sr_vs_pace": sql_round(g.pace_runs * 100.0 / g.pace_faced, 1)})
    return res.sort_values(["spin_overs_pct", "city"], ascending=[False, True], kind="mergesort").reset_index(drop=True)


# ------------------------------------------------------------------------------------------- compare
def same(sql_df, pd_df):
    """True when both have the same columns, the same rows in the same order, and the same values."""
    if list(sql_df.columns) != list(pd_df.columns):
        return False, f"columns differ: {list(sql_df.columns)} vs {list(pd_df.columns)}"
    if len(sql_df) != len(pd_df):
        return False, f"{len(sql_df)} SQL rows vs {len(pd_df)} pandas rows"
    for c in sql_df.columns:
        a, b = sql_df[c].reset_index(drop=True), pd_df[c].reset_index(drop=True)
        if pd.api.types.is_numeric_dtype(a) or pd.api.types.is_numeric_dtype(b):
            a, b = pd.to_numeric(a, errors="coerce").astype(float), pd.to_numeric(b, errors="coerce").astype(float)
            ok = np.isclose(a, b, rtol=0, atol=1e-9, equal_nan=True)
        else:
            ok = (a.fillna("").astype(str) == b.fillna("").astype(str)).to_numpy()
        if not ok.all():
            i = int(np.argmin(ok))
            return False, f"column {c}, row {i}: SQL {a[i]!r} vs pandas {b[i]!r}"
    return True, ""


def cases():
    """every query, with every parameter setting the dashboard and run_analysis.py use"""
    import app                             # the dashboard's default minimum-balls settings
    csk_min = app.CSK_MIN_BALLS

    def mb(key, s):
        return app.MIN_DEFAULTS[key][0] if s == q.ALL_SEASONS else app.MIN_DEFAULTS[key][1]

    yield "Q1 phase gaps", q.Q1_PHASE_GAPS, {}, q1_phase_gaps, {}
    yield "Q1 over by over", q.Q1_OVER_GAPS, {}, q1_over_gaps, {}
    for s in SEASONS:
        yield f"Q1b middle overs by type, {s}", q.Q1B_MIDDLE_BY_TYPE, {"season": s}, q1b_middle_by_type, {"season": s}
        yield (f"Q1b CSK batters vs spin, {s}", q.Q1B_CSK_VS_SPIN, {"season": s, "min_balls": csk_min},
               q1b_csk_vs_spin, {"season": s, "min_balls": csk_min})
        yield (f"Q1b best batters vs spin, middle overs, {s}", q.Q5_BEST_VS_TYPE,
               {"bowl_type": "spin", "phase": "Middle", "season": s, "min_balls": mb("q1b", s)},
               q5_best_vs_type, {"bowl_type": "spin", "phase": "Middle", "season": s, "min_balls": mb("q1b", s)})
        yield (f"Q2 death batters, {s}", q.Q2_DEATH_BATTERS, {"season": s, "min_balls": mb("q2", s)},
               q2_death_batters, {"season": s, "min_balls": mb("q2", s)})
        yield (f"Q3 powerplay bowlers, {s}", q.Q3_POWERPLAY_BOWLERS, {"season": s, "min_balls": mb("q3", s)},
               q3_powerplay_bowlers, {"season": s, "min_balls": mb("q3", s)})
        for bt in ("spin", "pace"):
            yield (f"Q5 best batters vs {bt}, {s}", q.Q5_BEST_VS_TYPE,
                   {"bowl_type": bt, "season": s, "min_balls": mb("q5", s)},
                   q5_best_vs_type, {"bowl_type": bt, "season": s, "min_balls": mb("q5", s)})
    yield "Q4 top-two share, all teams", q.Q4_DEPENDENCE, {}, q4_dependence, {}
    yield "Q4 CSK with and without key players", q.Q4_WITH_WITHOUT, {}, q4_with_without, {}
    yield "Q5 Chepauk, CSK vs visitors", q.Q5_CHEPAUK, {}, q5_chepauk, {}
    yield "Q5 grounds: run rate and spin", q.Q5_VENUE_SPIN, {}, q5_venue_spin, {}


def main():
    t = load_tables()
    b = build_balls(t)
    rows, failed = [], 0
    for label, sql, params, fn, kwargs in cases():
        sql_df = q.run(sql, **params)
        pd_df = fn(b, t, **kwargs)
        ok, why = same(sql_df, pd_df)
        failed += not ok
        rows.append({"comparison": label, "rows": len(sql_df), "columns": sql_df.shape[1],
                     "result": "match" if ok else "DIFFERENT", "detail": why})
        print(f"  {'match    ' if ok else 'DIFFERENT'}  {len(sql_df):>4} rows  {label}" + (f"  ({why})" if why else ""))
    os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
    pd.DataFrame(rows).to_csv(os.path.join(HERE, "results", "pandas_vs_sql.csv"), index=False)
    total_rows = sum(r["rows"] for r in rows)
    print(f"\n{len(rows) - failed} of {len(rows)} comparisons match ({total_rows:,} result rows), "
          f"written to results/pandas_vs_sql.csv")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
