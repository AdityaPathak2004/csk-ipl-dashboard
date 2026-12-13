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
#   2. 1NF      flatten the nested JSON into one row per ball with only single values in each column
#               (written to data/interim/ so the non-normalized form can be inspected)
#   3. 3NF      split the flat rows into entity tables (seasons, teams, venues, players, matches, innings,
#               deliveries, ...) linked by keys, then load them into SQLite using data/schema.sql
#   4. Check    foreign keys, row counts, and that every run in the raw data is in the database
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


# ---------------------------------------------------------------------------------------- 3. third normal form
class Ids:
    """Hands out surrogate keys 1, 2, 3, ... in order of first appearance."""

    def __init__(self):
        self.ids = {}

    def __call__(self, key):
        if key not in self.ids:
            self.ids[key] = len(self.ids) + 1
        return self.ids[key]


def split_venue(text):
    """'MA Chidambaram Stadium, Chennai' -> ('MA Chidambaram Stadium', 'Chennai'): one fact per column (1NF)."""
    name, city = text.rsplit(",", 1)
    return name.strip(), city.strip()


def ordinal_number(match_name):
    """'Chennai Super Kings vs Royal Challengers Bengaluru, 1st Match' -> 1; play-off names -> None."""
    found = re.search(r",\s*(\d+)(?:st|nd|rd|th) Match\b", match_name or "")
    return int(found.group(1)) if found else None


def normalize(cricsheet, flat, xi):
    fixtures = read_csv("cricketdata_fixtures.csv")
    profiles = read_csv("cricketdata_players.csv")
    fixes = read_csv("manual_fixes.csv")

    season_id, team_id, venue_id, style_id = Ids(), Ids(), Ids(), Ids()
    seasons, teams, venues, styles = {}, {}, {}, {}

    # lookup tables from the fixture list
    for f in fixtures:
        seasons[season_id(int(f["season"]))] = (int(f["season"]), f["api_series_id"])
        for name, short in ((f["team1"], f["team1_short"]), (f["team2"], f["team2_short"])):
            teams[team_id(name)] = (name, short)
        venues[venue_id(split_venue(f["venue"]))] = split_venue(f["venue"])

    # players: CricketData.org profile + Cricsheet name, with the manual fixes applied
    cricsheet_names = {}                     # the first spelling Cricsheet uses for each player ID
    for row in xi:
        cricsheet_names.setdefault(row[3], row[2])
    for row in flat:
        for name_col, id_col in ((15, 16), (17, 18), (19, 20), (28, 29)):
            if row[id_col]:
                cricsheet_names.setdefault(row[id_col], row[name_col])
    fix = {(r["cricsheet_id"], r["field"]): r["value"] for r in fixes}
    players, player_id = {}, {}
    for n, p in enumerate(profiles, 1):
        cid = p["cricsheet_id"]
        style = fix.get((cid, "bowling_style"), p["bowling_style"])
        sid = None
        if style:
            sid = style_id(style)
            styles[sid] = (style, "spin" if any(w in style.lower() for w in SPIN_WORDS) else "pace")
        players[n] = (p["full_name"], cid, cricsheet_names.get(cid), p["api_player_id"], p["batting_hand"], sid)
        player_id[cid] = n
    missing = set(cricsheet_names) - set(player_id)
    assert not missing, f"players in the ball-by-ball data with no profile: {sorted(missing)}"
    unused = set(player_id) - set(cricsheet_names)
    assert not unused, f"profiles for players who never appear: {sorted(unused)}"

    # matches: each fixture, linked to its Cricsheet file by date and the two teams
    by_key = {(m["info"]["dates"][0], frozenset(m["info"]["teams"])): cid for cid, m in cricsheet.items()}
    assert len(by_key) == len(cricsheet), "two Cricsheet matches share a date and teams"
    matches, match_id, linked = {}, {}, set()
    for n, f in enumerate(fixtures, 1):
        cid = by_key.get((f["match_date"], frozenset((f["team1"], f["team2"]))))
        venue = venue_id(split_venue(f["venue"]))
        season = season_id(int(f["season"]))
        if cid is None:        # no ball-by-ball record: the fixture list is the only source
            matches[n] = (season, f["api_match_id"], None, f["match_date"], "League", ordinal_number(f["match_name"]),
                          venue, team_id(f["team1"]), team_id(f["team2"]), None, None, "no result", None, None, None,
                          None)
            continue
        linked.add(cid)
        match_id[cid] = n
        info = cricsheet[cid]["info"]
        out = info["outcome"]
        if "winner" in out:
            result, winner = "win", out["winner"]
        else:
            result, winner = out["result"], out.get("eliminator")   # a tie is decided by a super over
        event = info.get("event", {})
        matches[n] = (season, f["api_match_id"], cid, info["dates"][0], event.get("stage", "League"),
                      event.get("match_number"), venue, team_id(f["team1"]), team_id(f["team2"]),
                      team_id(info["toss"]["winner"]), info["toss"]["decision"], result,
                      team_id(winner) if winner else None, out.get("by", {}).get("runs"),
                      out.get("by", {}).get("wickets"), out.get("method"))
    assert linked == set(cricsheet), f"Cricsheet matches missing from the fixture list: {set(cricsheet) - linked}"

    lineups = [(match_id[cid], player_id[pid], team_id(team)) for cid, team, _, pid in xi]

    innings, innings_id = {}, {}
    deliveries, extras, wickets = [], [], []
    for row in flat:
        key = (row[0], row[10])
        if key not in innings_id:
            innings_id[key] = len(innings_id) + 1
            innings[innings_id[key]] = (match_id[row[0]], row[10], team_id(row[11]), team_id(row[12]))
        did = len(deliveries) + 1
        deliveries.append((did, innings_id[key], row[13], row[14], player_id[row[16]], player_id[row[18]],
                           player_id[row[20]], row[21]))
        for t, runs in zip(EXTRA_TYPES, row[22:27]):
            if runs:
                extras.append((did, t, runs))
        if row[27]:
            wickets.append((did, player_id[row[29]], row[27]))

    phases = {n: p for n, p in enumerate(PHASES, 1)}
    return dict(seasons=seasons, teams=teams, venues=venues, phases=phases, bowling_styles=styles,
                players=players, matches=matches, lineups=lineups, innings=innings, deliveries=deliveries,
                delivery_extras=extras, wickets=wickets)


def load(tables):
    tmp = DB + ".building"
    if os.path.exists(tmp):
        os.remove(tmp)
    con = sqlite3.connect(tmp)
    with open(SCHEMA, encoding="utf-8") as f:
        con.executescript(f.read())

    def put(table, rows, keyed=True):
        rows = [(k,) + tuple(v) for k, v in rows.items()] if keyed else rows
        marks = ",".join("?" * len(rows[0]))
        con.executemany(f"INSERT INTO {table} VALUES ({marks})", rows)

    for t in ("seasons", "teams", "venues", "phases", "bowling_styles", "players", "matches"):
        put(t, tables[t])
    put("lineups", tables["lineups"], keyed=False)
    put("innings", tables["innings"])
    for t in ("deliveries", "delivery_extras", "wickets"):
        put(t, tables[t], keyed=False)
    con.commit()
    return con, tmp


# ---------------------------------------------------------------------------------------- 4. checks
def check(con, cricsheet):
    bad = con.execute("PRAGMA foreign_key_check").fetchall()
    assert not bad, f"foreign key errors: {bad[:5]}"
    assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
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

    print("2. First normal form: one row per ball ...")
    flat, xi = flatten(cricsheet)
    os.makedirs(INTERIM, exist_ok=True)
    write_csv(os.path.join(INTERIM, "deliveries_1nf.csv"), FLAT_HEADER, flat)
    write_csv(os.path.join(INTERIM, "lineups_1nf.csv"), ["cricsheet_match_id", "team", "player", "player_cricsheet_id"], xi)
    print(f"   {len(flat):,} balls and {len(xi):,} playing-XI rows written to data/interim/")

    print("3. Third normal form: splitting into tables and loading SQLite ...")
    tables = normalize(cricsheet, flat, xi)
    con, tmp = load(tables)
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
