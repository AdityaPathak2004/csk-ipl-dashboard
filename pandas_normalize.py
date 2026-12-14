# The normalization again, in pandas: builds the 12 tables of data/ipl.db from the same first-normal-form
# files that build_database.py loads into SQLite, with merge/concat/drop_duplicates in place of the SQL in
# data/normalize.sql, and compares every table with the database.
#
#   python pandas_normalize.py        (pandas_analysis.py also runs it first)
#
# Needs data/interim/*_1nf.csv, which build_database.py writes.

import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
INTERIM = os.path.join(HERE, "data", "interim")
RAW = os.path.join(HERE, "data", "raw")
EXTRA_TYPES = ["wides", "noballs", "byes", "legbyes", "penalty"]
KEYS = {"seasons": ["season_id"], "teams": ["team_id"], "venues": ["venue_id"], "phases": ["phase_id"],
        "bowling_styles": ["bowling_style_id"], "players": ["player_id"], "matches": ["match_id"],
        "lineups": ["match_id", "player_id"], "innings": ["innings_id"], "deliveries": ["delivery_id"],
        "delivery_extras": ["delivery_id", "extra_type"], "wickets": ["delivery_id", "player_out_id"]}


def read(path, numeric=()):
    """Read a CSV as text, then turn the named columns into numbers. (Letting pandas guess the types would
    turn an ID such as '12e45678' into a number, and an integer column with gaps into floats.)"""
    df = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""])     # only a blank cell is missing
    for c in numeric:
        df[c] = pd.to_numeric(df[c]).astype("Int64")
    return df.reset_index(drop=True)


def first_seen(df, cols, id_name):
    """One row per distinct value of cols, numbered 1, 2, 3, ... in order of first appearance
    (the SQL does the same with ROW_NUMBER() OVER (ORDER BY MIN(rowid)) ... GROUP BY cols)."""
    out = df.drop_duplicates(cols)[cols].reset_index(drop=True)
    out.insert(0, id_name, np.arange(1, len(out) + 1))
    return out


def build_tables():
    balls = read(os.path.join(INTERIM, "deliveries_1nf.csv"),
                 ["season", "innings_no", "over_no", "ball_seq", "batter_runs"] + [f"extras_{t}" for t in EXTRA_TYPES])
    xi = read(os.path.join(INTERIM, "lineups_1nf.csv"))
    cm = read(os.path.join(INTERIM, "matches_1nf.csv"), ["season", "win_by_runs", "win_by_wickets", "match_number"])
    fx = read(os.path.join(INTERIM, "fixtures_1nf.csv"), ["season", "match_number"])
    prof = read(os.path.join(RAW, "cricketdata_players.csv"))
    fixes = read(os.path.join(RAW, "manual_fixes.csv"))
    t = {}

    # lookup tables
    s = first_seen(fx, ["season"], "season_id")
    t["seasons"] = s.merge(fx.groupby("season", as_index=False).api_series_id.min(), on="season") \
                    .rename(columns={"season": "year"})
    named = pd.concat([fx[["team1", "team1_short"]].set_axis(["name", "short_name"], axis=1).assign(pos=fx.index * 2),
                       fx[["team2", "team2_short"]].set_axis(["name", "short_name"], axis=1).assign(pos=fx.index * 2 + 1)])
    named = named.sort_values("pos", kind="mergesort")
    t["teams"] = first_seen(named, ["name"], "team_id").merge(
        named.groupby("name", as_index=False).short_name.min(), on="name")
    t["venues"] = first_seen(fx, ["venue_name", "venue_city"], "venue_id") \
        .rename(columns={"venue_name": "name", "venue_city": "city"})
    t["phases"] = pd.DataFrame({"phase_id": [1, 2, 3], "phase_name": ["Powerplay", "Middle", "Death"],
                                "first_over": [1, 7, 16], "last_over": [6, 15, 20]})
    fix = fixes[fixes.field == "bowling_style"][["cricsheet_id", "value"]]
    prof = prof.merge(fix, on="cricsheet_id", how="left")
    prof["style_name"] = prof.value.fillna(prof.bowling_style)
    styles = first_seen(prof.dropna(subset=["style_name"]), ["style_name"], "bowling_style_id")
    # SQL's LIKE ignores case; str.contains has to be told to
    styles["pace_or_spin"] = np.where(styles.style_name.str.contains("offbreak|legbreak|orthodox|wrist", case=False),
                                      "spin", "pace")
    t["bowling_styles"] = styles

    # players, with the first spelling Cricsheet uses for each
    n = len(xi)
    parts = [xi[["player_cricsheet_id", "player"]].set_axis(["cricsheet_id", "name"], axis=1).assign(pos=xi.index)]
    for k, (idc, namec) in enumerate([("batter_cricsheet_id", "batter"), ("non_striker_cricsheet_id", "non_striker"),
                                      ("bowler_cricsheet_id", "bowler"), ("player_out_cricsheet_id", "player_out")]):
        parts.append(balls[[idc, namec]].set_axis(["cricsheet_id", "name"], axis=1).assign(pos=n + balls.index * 4 + k))
    spell = pd.concat(parts).dropna(subset=["cricsheet_id"]).sort_values("pos", kind="mergesort") \
              .drop_duplicates("cricsheet_id")[["cricsheet_id", "name"]].rename(columns={"name": "cricsheet_name"})
    pl = prof.assign(player_id=np.arange(1, len(prof) + 1)).merge(spell, on="cricsheet_id", how="left") \
             .merge(styles[["bowling_style_id", "style_name"]], on="style_name", how="left")
    t["players"] = pl[["player_id", "full_name", "cricsheet_id", "cricsheet_name", "api_player_id", "batting_hand",
                       "bowling_style_id"]]

    # matches: SQL joins on date and (team1, team2) in either order with an OR; merge needs equal keys, so
    # both sides get a key made of the date and the two team names in alphabetical order
    def pair_key(df):
        a, b = df.team1.where(df.team1 < df.team2, df.team2), df.team2.where(df.team1 < df.team2, df.team1)
        return df.match_date + "|" + a + "|" + b
    m = fx.assign(match_id=np.arange(1, len(fx) + 1), key=pair_key(fx)) \
          .merge(cm.drop(columns=["season", "venue", "city", "team1", "team2", "match_date"])
                   .assign(key=pair_key(cm), match_number_cs=cm.match_number).drop(columns="match_number"),
                 on="key", how="left")
    tid = t["teams"].set_index("name").team_id
    m = m.merge(t["seasons"][["season_id", "year"]], left_on="season", right_on="year") \
         .merge(t["venues"], left_on=["venue_name", "venue_city"], right_on=["name", "city"]) \
         .sort_values("match_id")
    linked = m.cricsheet_match_id.notna()
    t["matches"] = pd.DataFrame({
        "match_id": m.match_id, "season_id": m.season_id, "api_match_id": m.api_match_id,
        "cricsheet_id": m.cricsheet_match_id, "match_date": m.match_date,
        "stage": m.stage.fillna("League"),
        "match_number": m.match_number_cs.where(linked, m.match_number),
        "venue_id": m.venue_id, "team1_id": m.team1.map(tid), "team2_id": m.team2.map(tid),
        "toss_winner_id": m.toss_winner.map(tid), "toss_decision": m.toss_decision,
        "result": np.select([~linked, m.outcome_winner.notna()], ["no result", "win"], m.outcome_result),
        "winner_id": m.outcome_winner.fillna(m.outcome_eliminator).map(tid),
        "win_by_runs": m.win_by_runs, "win_by_wickets": m.win_by_wickets, "method": m.method}).reset_index(drop=True)

    mid = t["matches"].dropna(subset=["cricsheet_id"]).set_index("cricsheet_id").match_id
    pid = t["players"].set_index("cricsheet_id").player_id
    t["lineups"] = pd.DataFrame({"match_id": xi.cricsheet_match_id.map(mid), "player_id": xi.player_cricsheet_id.map(pid),
                                 "team_id": xi.team.map(tid)})

    inn = first_seen(balls, ["cricsheet_match_id", "innings_no"], "innings_id") \
        .merge(balls.drop_duplicates(["cricsheet_match_id", "innings_no"])[
               ["cricsheet_match_id", "innings_no", "batting_team", "bowling_team"]],
               on=["cricsheet_match_id", "innings_no"])
    t["innings"] = pd.DataFrame({"innings_id": inn.innings_id, "match_id": inn.cricsheet_match_id.map(mid),
                                 "innings_no": inn.innings_no, "batting_team_id": inn.batting_team.map(tid),
                                 "bowling_team_id": inn.bowling_team.map(tid)})

    did = np.arange(1, len(balls) + 1)                               # SQL: the staging table's rowid
    b = balls.merge(inn[["cricsheet_match_id", "innings_no", "innings_id"]], on=["cricsheet_match_id", "innings_no"],
                    how="left")
    t["deliveries"] = pd.DataFrame({"delivery_id": did, "innings_id": b.innings_id, "over_no": b.over_no,
                                    "ball_seq": b.ball_seq, "batter_id": b.batter_cricsheet_id.map(pid),
                                    "non_striker_id": b.non_striker_cricsheet_id.map(pid),
                                    "bowler_id": b.bowler_cricsheet_id.map(pid), "batter_runs": b.batter_runs})
    # the five extras columns become rows: melt is pandas' UNPIVOT (five SELECTs joined by UNION ALL in SQL)
    ex = balls[[f"extras_{x}" for x in EXTRA_TYPES]].assign(delivery_id=did) \
        .melt(id_vars="delivery_id", var_name="extra_type", value_name="runs")
    ex = ex[ex.runs.fillna(0) > 0]
    t["delivery_extras"] = ex.assign(extra_type=ex.extra_type.str.replace("extras_", "", regex=False))
    w = balls.assign(delivery_id=did).dropna(subset=["wicket_kind"])
    t["wickets"] = pd.DataFrame({"delivery_id": w.delivery_id, "player_out_id": w.player_out_cricsheet_id.map(pid),
                                 "kind": w.wicket_kind})
    return t


def compare_with_database(con):
    """Every pandas table against the same SQLite table: same columns, rows and values."""
    from pandas_analysis import same
    t = build_tables()
    rows = []
    for name, keys in KEYS.items():
        db = pd.read_sql_query(f"SELECT * FROM {name}", con)
        mine = t[name][list(db.columns)]
        db = db.sort_values(keys).reset_index(drop=True)
        mine = mine.sort_values(keys).reset_index(drop=True)
        ok, why = same(db, mine)
        rows.append({"table": name, "rows": len(db), "pandas_rows": len(mine),
                     "result": "match" if ok else "DIFFERENT", "detail": why})
    return pd.DataFrame(rows)


if __name__ == "__main__":
    import queries as q
    con = q.get_con()
    res = compare_with_database(con)
    con.close()
    print(res.to_string(index=False))
    sys.exit(0 if (res.result == "match").all() else 1)
