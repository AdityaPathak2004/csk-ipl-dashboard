# Builds data/ipl.db, the normalized (3NF) SQLite database, from the raw, non-normalized source files.
#
#   python build_database.py
#
# Raw inputs (data/raw/):
#   ipl_json.zip              Cricsheet ball-by-ball data for every IPL match, as downloaded from
#                             https://cricsheet.org/downloads/ (one nested JSON file per match)
#   cricketdata_fixtures.csv  CricketData.org fixture list: one row per fixture, team and venue names repeated
#   cricketdata_players.csv   CricketData.org player profiles: full name, batting hand, bowling style
#   manual_fixes.csv          the three bowling styles CricketData.org was missing
#
# Steps, each printed as it runs:
#   1. Extract  read every 2024-26 match from the Cricsheet zip
#   2. 1NF      Python flattens the nested JSON (and the fixture list's "ground, city" text) so that every
#               column holds one value; the files go to data/interim/ so the flat form can be inspected
#   3. 3NF      SQL does the rest: the flat files are loaded into staging tables, SQL queries check that the
#               dependencies hold, data/schema.sql creates the 3NF tables and data/normalize.sql fills them
#               with INSERT ... SELECT statements and joins
#   4. Check    foreign keys, integrity, and that every run in the raw data is in the database
#
# Uses only the Python standard library and sqlite3.

import csv
import io
import json
import os
import re
import sqlite3
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "data", "raw")
INTERIM = os.path.join(HERE, "data", "interim")
DB = os.path.join(HERE, "data", "ipl.db")
SCHEMA = os.path.join(HERE, "data", "schema.sql")
NORMALIZE = os.path.join(HERE, "data", "normalize.sql")

SEASONS = {"2024", "2025", "2026"}
PHASES = [("Powerplay", 1, 6), ("Middle", 7, 15), ("Death", 16, 20)]
SPIN_WORDS = ("offbreak", "legbreak", "orthodox", "wrist")
EXTRA_TYPES = ("wides", "noballs", "byes", "legbyes", "penalty")


def read_csv(name):
    with open(os.path.join(RAW, name), newline="", encoding="utf-8") as f:
        return [{k: (v if v != "" else None) for k, v in row.items()} for row in csv.DictReader(f)]


def write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


# ---------------------------------------------------------------------------------------- 1. extract
def extract_cricsheet():
    """Every IPL match of 2024-26 from the Cricsheet zip, as parsed JSON, keyed by Cricsheet match ID."""
    matches = {}
    with zipfile.ZipFile(os.path.join(RAW, "ipl_json.zip")) as z:
        for name in z.namelist():
            if not name.endswith(".json"):
                continue
            match = json.load(io.TextIOWrapper(z.open(name), encoding="utf-8"))
            if str(match["info"].get("season")) in SEASONS:
                matches[name[:-5]] = match
    return matches


# ---------------------------------------------------------------------------------------- 2. first normal form
FLAT_HEADER = ["cricsheet_match_id", "season", "match_date", "venue", "city", "team1", "team2", "toss_winner",
               "toss_decision", "winner", "innings_no", "batting_team", "bowling_team", "over_no", "ball_seq",
               "batter", "batter_cricsheet_id", "non_striker", "non_striker_cricsheet_id", "bowler",
               "bowler_cricsheet_id", "batter_runs"] + [f"extras_{t}" for t in EXTRA_TYPES] + \
              ["wicket_kind", "player_out", "player_out_cricsheet_id"]


def flatten(cricsheet):
    """Nested JSON -> one row per ball (1NF): no lists, no nested objects, one value per column.

    Match facts (date, venue, teams, toss, winner) are repeated on every ball of the match, and player
    names on every ball they faced or bowled: that repetition is what the next step removes."""
    balls, xi = [], []
    for cid, m in sorted(cricsheet.items(), key=lambda kv: (kv[1]["info"]["dates"][0], kv[0])):
        info = m["info"]
        reg = info["registry"]["people"]
        t1, t2 = info["teams"]
        winner = info["outcome"].get("winner") or info["outcome"].get("eliminator")
        for team, names in info["players"].items():
            for p in names:
                xi.append([cid, team, p, reg[p]])
        innings = [inn for inn in m["innings"] if not inn.get("super_over")]
        for inn_no, inn in enumerate(innings, 1):
            batting = inn["team"]
            bowling = t2 if batting == t1 else t1
            for over in inn.get("overs", []):
                for seq, d in enumerate(over["deliveries"], 1):
                    wickets = d.get("wickets", [])
                    assert len(wickets) <= 1, f"two wickets on one ball in {cid}"
                    w = wickets[0] if wickets else {}
                    extras = d.get("extras", {})
                    assert set(extras) <= set(EXTRA_TYPES), extras
                    balls.append([cid, info["season"], info["dates"][0], info["venue"], info.get("city"), t1, t2,
                                  info["toss"]["winner"], info["toss"]["decision"], winner, inn_no, batting, bowling,
                                  over["over"] + 1, seq, d["batter"], reg[d["batter"]], d["non_striker"],
                                  reg[d["non_striker"]], d["bowler"], reg[d["bowler"]], d["runs"]["batter"]]
                                 + [extras.get(t) for t in EXTRA_TYPES]
                                 + [w.get("kind"), w.get("player_out"),
                                    reg[w["player_out"]] if w else None])
    return balls, xi


MATCH_HEADER = ["cricsheet_match_id", "season", "match_date", "venue", "city", "team1", "team2", "toss_winner",
                "toss_decision", "outcome_winner", "outcome_eliminator", "outcome_result", "win_by_runs",
                "win_by_wickets", "method", "stage", "match_number"]


def flatten_matches(cricsheet):
    """Each match's info block -> one row per match (1NF), keeping Cricsheet's own fields as they are.
    Deciding what they mean (result, winner of a tie, default stage) is left to the SQL in normalize.sql."""
    rows = []
    for cid, m in sorted(cricsheet.items(), key=lambda kv: (kv[1]["info"]["dates"][0], kv[0])):
        info, out = m["info"], m["info"]["outcome"]
        event = info.get("event", {})
        rows.append([cid, info["season"], info["dates"][0], info["venue"], info.get("city"), *info["teams"],
                     info["toss"]["winner"], info["toss"]["decision"], out.get("winner"), out.get("eliminator"),
                     out.get("result"), out.get("by", {}).get("runs"), out.get("by", {}).get("wickets"),
                     out.get("method"), event.get("stage"), event.get("match_number")])
    return rows


FIXTURE_HEADER = ["api_match_id", "api_series_id", "season", "match_date", "match_name", "match_number",
                  "venue_name", "venue_city", "team1", "team1_short", "team2", "team2_short", "status"]


def flatten_fixtures():
    """CricketData.org's fixture list -> 1NF: 'MA Chidambaram Stadium, Chennai' holds two facts, so it is split
    into ground and city, and the match number is read out of the match name ('..., 1st Match' -> 1)."""
    rows = []
    for f in read_csv("cricketdata_fixtures.csv"):
        name, city = (part.strip() for part in f["venue"].rsplit(",", 1))
        number = re.search(r",\s*(\d+)(?:st|nd|rd|th) Match\b", f["match_name"] or "")
        rows.append([f["api_match_id"], f["api_series_id"], f["season"], f["match_date"], f["match_name"],
                     int(number.group(1)) if number else None, name, city, f["team1"], f["team1_short"],
                     f["team2"], f["team2_short"], f["status"]])
    return rows


# ---------------------------------------------------------------------------------------- 3. third normal form (SQL)
# Staging tables hold the 1NF files exactly as written, one row per line, in file order. normalize.sql turns
# them into the 3NF tables. The declared types make SQLite store numbers as numbers.
STAGING = {
    "stg_balls": ("interim/deliveries_1nf.csv", """
        cricsheet_match_id TEXT, season INTEGER, match_date TEXT, venue TEXT, city TEXT, team1 TEXT, team2 TEXT,
        toss_winner TEXT, toss_decision TEXT, winner TEXT, innings_no INTEGER, batting_team TEXT,
        bowling_team TEXT, over_no INTEGER, ball_seq INTEGER, batter TEXT, batter_cricsheet_id TEXT,
        non_striker TEXT, non_striker_cricsheet_id TEXT, bowler TEXT, bowler_cricsheet_id TEXT,
        batter_runs INTEGER, extras_wides INTEGER, extras_noballs INTEGER, extras_byes INTEGER,
        extras_legbyes INTEGER, extras_penalty INTEGER, wicket_kind TEXT, player_out TEXT,
        player_out_cricsheet_id TEXT"""),
    "stg_xi": ("interim/lineups_1nf.csv", "cricsheet_match_id TEXT, team TEXT, player TEXT, player_cricsheet_id TEXT"),
    "stg_matches": ("interim/matches_1nf.csv", """
        cricsheet_match_id TEXT, season INTEGER, match_date TEXT, venue TEXT, city TEXT, team1 TEXT, team2 TEXT,
        toss_winner TEXT, toss_decision TEXT, outcome_winner TEXT, outcome_eliminator TEXT, outcome_result TEXT,
        win_by_runs INTEGER, win_by_wickets INTEGER, method TEXT, stage TEXT, match_number INTEGER"""),
    "stg_fixtures": ("interim/fixtures_1nf.csv", """
        api_match_id TEXT, api_series_id TEXT, season INTEGER, match_date TEXT, match_name TEXT,
        match_number INTEGER, venue_name TEXT, venue_city TEXT, team1 TEXT, team1_short TEXT, team2 TEXT,
        team2_short TEXT, status TEXT"""),
    "stg_profiles": ("raw/cricketdata_players.csv", """
        api_player_id TEXT, full_name TEXT, batting_hand TEXT, bowling_style TEXT, cricsheet_id TEXT"""),
    "stg_fixes": ("raw/manual_fixes.csv", "cricsheet_id TEXT, full_name TEXT, field TEXT, value TEXT, reason TEXT"),
}

# Before splitting, check in SQL that each dependency the split relies on really holds in the flat data,
# and that every name can be matched. Each query counts the rows that break the rule; all must be 0.
CHECKS_1NF = {
    "match facts are the same on every ball of a match (match -> date, venue, teams, toss, winner)": """
        SELECT COUNT(*) FROM (SELECT cricsheet_match_id FROM stg_balls GROUP BY cricsheet_match_id
            HAVING COUNT(DISTINCT season || '|' || match_date || '|' || venue || '|' || IFNULL(city, '') || '|' ||
                   team1 || '|' || team2 || '|' || toss_winner || '|' || toss_decision || '|' ||
                   IFNULL(winner, '')) > 1)""",
    "each innings has one batting and one bowling team ((match, innings) -> teams)": """
        SELECT COUNT(*) FROM (SELECT 1 FROM stg_balls GROUP BY cricsheet_match_id, innings_no
            HAVING COUNT(DISTINCT batting_team || '|' || bowling_team) > 1)""",
    "each ball appears once ((match, innings, over, ball) is a key)": """
        SELECT COUNT(*) FROM (SELECT 1 FROM stg_balls GROUP BY cricsheet_match_id, innings_no, over_no, ball_seq
            HAVING COUNT(*) > 1)""",
    "each season has one series ID (year -> series)": """
        SELECT COUNT(*) FROM (SELECT 1 FROM stg_fixtures GROUP BY season HAVING COUNT(DISTINCT api_series_id) > 1)""",
    "each team name has one short name (team -> short name)": """
        SELECT COUNT(*) FROM (SELECT name FROM (SELECT team1 AS name, team1_short AS s FROM stg_fixtures
                                                UNION ALL SELECT team2, team2_short FROM stg_fixtures)
                              GROUP BY name HAVING COUNT(DISTINCT s) > 1)""",
    "each player ID has one profile": """
        SELECT COUNT(*) FROM (SELECT 1 FROM stg_profiles GROUP BY cricsheet_id HAVING COUNT(*) > 1)""",
    "every player in the ball-by-ball data has a profile": """
        SELECT COUNT(*) FROM (SELECT batter_cricsheet_id AS id FROM stg_balls
                              UNION SELECT non_striker_cricsheet_id FROM stg_balls
                              UNION SELECT bowler_cricsheet_id FROM stg_balls
                              UNION SELECT player_cricsheet_id FROM stg_xi) u
        WHERE id NOT IN (SELECT cricsheet_id FROM stg_profiles)""",
    "every profile belongs to a player who appears": """
        SELECT COUNT(*) FROM stg_profiles WHERE cricsheet_id NOT IN (
            SELECT batter_cricsheet_id FROM stg_balls UNION SELECT non_striker_cricsheet_id FROM stg_balls
            UNION SELECT bowler_cricsheet_id FROM stg_balls UNION SELECT player_cricsheet_id FROM stg_xi)""",
    "every Cricsheet match matches exactly one fixture (by date and teams)": """
        SELECT COUNT(*) FROM stg_matches m WHERE (SELECT COUNT(*) FROM stg_fixtures f
            WHERE f.match_date = m.match_date AND ((f.team1 = m.team1 AND f.team2 = m.team2)
                                                OR (f.team1 = m.team2 AND f.team2 = m.team1))) <> 1""",
}


def load_staging(con):
    for table, (path, columns) in STAGING.items():
        con.execute(f"CREATE TABLE {table} ({columns})")
        with open(os.path.join(HERE, "data", path), newline="", encoding="utf-8") as f:
            reader = csv.reader(f)
            next(reader)
            rows = [[v if v != "" else None for v in row] for row in reader]
        marks = ",".join("?" * len(rows[0]))
        con.executemany(f"INSERT INTO {table} VALUES ({marks})", rows)


def normalize(con):
    """Create the empty 3NF tables (schema.sql), fill them from the staging tables (normalize.sql), and drop
    the staging tables."""
    with open(SCHEMA, encoding="utf-8") as f:
        con.executescript(f.read())
    with open(NORMALIZE, encoding="utf-8") as f:
        con.executescript(f.read())
    for table in STAGING:
        con.execute(f"DROP TABLE {table}")
    con.commit()
    con.execute("VACUUM")


# ---------------------------------------------------------------------------------------- 4. checks
def check(con, cricsheet):
    bad = con.execute("PRAGMA foreign_key_check").fetchall()
    assert not bad, f"foreign key errors: {bad[:5]}"
    assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    # innings.bowling_team_id is kept for simpler queries, so check that it is always the match's other team
    odd = con.execute("""SELECT COUNT(*) FROM innings i JOIN matches m ON m.match_id = i.match_id
                         WHERE NOT ((i.batting_team_id = m.team1_id AND i.bowling_team_id = m.team2_id)
                                 OR (i.batting_team_id = m.team2_id AND i.bowling_team_id = m.team1_id))""").fetchone()[0]
    assert odd == 0, f"{odd} innings whose teams are not the match's two teams"
    # every run in the raw data is in the database, innings by innings
    for cid, m in cricsheet.items():
        for inn_no, inn in enumerate([i for i in m["innings"] if not i.get("super_over")], 1):
            raw = sum(d["runs"]["total"] for o in inn.get("overs", []) for d in o["deliveries"])
            db = con.execute("""SELECT COALESCE(SUM(total_runs), 0) FROM v_balls b
                                JOIN matches m ON m.match_id = b.match_id
                                WHERE m.cricsheet_id = ? AND b.innings_no = ?""", (cid, inn_no)).fetchone()[0]
            assert raw == db, f"runs differ in {cid} innings {inn_no}: raw {raw}, database {db}"


def main():
    print("1. Extract: reading the Cricsheet zip ...")
    cricsheet = extract_cricsheet()
    print(f"   {len(cricsheet)} matches from the 2024, 2025 and 2026 seasons")

    print("2. First normal form (Python): one value per column ...")
    flat, xi = flatten(cricsheet)
    os.makedirs(INTERIM, exist_ok=True)
    write_csv(os.path.join(INTERIM, "deliveries_1nf.csv"), FLAT_HEADER, flat)
    write_csv(os.path.join(INTERIM, "lineups_1nf.csv"), ["cricsheet_match_id", "team", "player", "player_cricsheet_id"], xi)
    write_csv(os.path.join(INTERIM, "matches_1nf.csv"), MATCH_HEADER, flatten_matches(cricsheet))
    write_csv(os.path.join(INTERIM, "fixtures_1nf.csv"), FIXTURE_HEADER, flatten_fixtures())
    print(f"   {len(flat):,} balls, {len(xi):,} playing-XI rows, {len(cricsheet)} matches and the fixture list "
          "written to data/interim/")

    print("3. Third normal form (SQL): staging tables -> schema.sql -> normalize.sql ...")
    tmp = DB + ".building"
    if os.path.exists(tmp):
        os.remove(tmp)
    con = sqlite3.connect(tmp)
    load_staging(con)
    for rule, sql in CHECKS_1NF.items():
        broken = con.execute(sql).fetchone()[0]
        assert broken == 0, f"{broken} rows break the rule: {rule}"
    print(f"   all {len(CHECKS_1NF)} dependency and matching checks hold in the flat data")
    normalize(con)

    print("4. Checks: foreign keys, integrity, runs per innings ...")
    check(con, cricsheet)
    for t in ("seasons", "teams", "venues", "phases", "bowling_styles", "players", "matches", "lineups", "innings",
              "deliveries", "delivery_extras", "wickets"):
        print(f"   {t:<16} {con.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]:>7,} rows")
    con.close()
    os.replace(tmp, DB)
    print("Done: data/ipl.db")


if __name__ == "__main__":
    main()
