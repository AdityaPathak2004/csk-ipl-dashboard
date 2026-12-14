# Exports the normalized database to plain files, so the data can be read without SQLite:
#   data/csv/<table>.csv one CSV per table
#   data/README.md       a data dictionary: each table, its row count and what each column means
#
#   python export_data.py
#
# data/ipl.db stays the source of truth (built by build_database.py from data/raw/); the dashboard and
# run_analysis.py read the database, not the CSVs. data/schema.sql (the tables) and data/normalize.sql (the
# SQL that fills them) are hand-written and run by build_database.py.

import csv
import os
import sqlite3

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "data", "ipl.db")
CSV_DIR = os.path.join(HERE, "data", "csv")

# table order: lookups first, then the tables that refer to them
TABLES = ["seasons", "teams", "venues", "phases", "bowling_styles", "players", "matches", "lineups", "innings",
          "deliveries", "delivery_extras", "wickets"]

ABOUT = {
    "seasons": ("One row per IPL season.", {
        "season_id": "Season key",
        "year": "Season year (2024, 2025, 2026)",
        "api_series_id": "CricketData.org series ID",
    }),
    "teams": ("The ten IPL franchises.", {
        "team_id": "Team key",
        "name": "Full team name",
        "short_name": "Abbreviation used in the dashboard (CSK, MI, RCB, ...)",
    }),
    "venues": ("Grounds where matches were played.", {
        "venue_id": "Venue key",
        "name": "Ground name, without the city",
        "city": "City",
    }),
    "phases": ("The three phases of a T20 innings.", {
        "phase_id": "Phase key",
        "phase_name": "Powerplay, Middle or Death",
        "first_over": "First over of the phase (overs are numbered 1 to 20)",
        "last_over": "Last over of the phase",
    }),
    "bowling_styles": ("Bowling styles, each classed as pace or spin.", {
        "bowling_style_id": "Bowling style key",
        "style_name": "Style, e.g. Right-arm offbreak",
        "pace_or_spin": "pace or spin",
    }),
    "players": ("Every player who appeared in a playing XI.", {
        "player_id": "Player key",
        "full_name": "Player's full name (CricketData.org)",
        "cricsheet_id": "Cricsheet player ID",
        "cricsheet_name": "Name as written in the Cricsheet ball-by-ball data",
        "api_player_id": "CricketData.org player ID",
        "batting_hand": "Right or Left",
        "bowling_style_id": "Bowling style (bowling_styles); empty for players who do not bowl",
    }),
    "matches": ("One row per fixture.", {
        "match_id": "Match key",
        "season_id": "Season (seasons)",
        "api_match_id": "CricketData.org match ID",
        "cricsheet_id": "Cricsheet match ID; empty for the 4 fixtures with no ball-by-ball record",
        "match_date": "Date, YYYY-MM-DD",
        "stage": "League, Qualifier 1, Eliminator, Qualifier 2 or Final",
        "match_number": "League match number; empty for play-offs",
        "venue_id": "Ground (venues)",
        "team1_id": "First team (teams)",
        "team2_id": "Second team (teams)",
        "toss_winner_id": "Team that won the toss (teams)",
        "toss_decision": "bat or field",
        "result": "win, tie or no result",
        "winner_id": "Winning team (teams); for a tie, the team that won the super over; empty for no result",
        "win_by_runs": "Winning margin in runs, when the team batting first won",
        "win_by_wickets": "Winning margin in wickets, when the team batting second won",
        "method": "D/L when the result was decided by the rain rule; otherwise empty",
    }),
    "lineups": ("The playing XI of each team in each match, including the impact substitute.", {
        "match_id": "Match (matches)",
        "player_id": "Player (players)",
        "team_id": "Team the player played for (teams)",
    }),
    "innings": ("One row per innings.", {
        "innings_id": "Innings key",
        "match_id": "Match (matches)",
        "innings_no": "1 (first innings) or 2 (second innings)",
        "batting_team_id": "Batting team (teams)",
        "bowling_team_id": "Bowling team (teams)",
    }),
    "deliveries": ("One row per ball bowled, including wides and no-balls.", {
        "delivery_id": "Delivery key",
        "innings_id": "Innings (innings)",
        "over_no": "Over, 1 to 20",
        "ball_seq": "Order of the ball within the over, counting wides and no-balls",
        "batter_id": "Batter on strike (players)",
        "non_striker_id": "Batter at the other end (players)",
        "bowler_id": "Bowler (players)",
        "batter_runs": "Runs off the bat",
    }),
    "delivery_extras": ("Extras on a ball, one row per kind; a no-ball that also runs byes has two rows.", {
        "delivery_id": "Delivery (deliveries)",
        "extra_type": "wides, noballs, byes, legbyes or penalty",
        "runs": "Runs of that kind",
    }),
    "wickets": ("One row per player dismissed.", {
        "delivery_id": "Delivery (deliveries)",
        "player_out_id": "Player who was out (players); not always the batter on strike",
        "kind": "How the player was out, e.g. caught, bowled, run out",
    }),
}

VIEWS = {
    "v_balls": "Every delivery joined to its innings, match, season, venue, phase, extras, wicket and the bowler's "
               "pace-or-spin class, with the per-ball flags the analysis uses: legal (not a wide or no-ball), faced (not a "
               "wide), total_runs, bowler_runs (runs charged to the bowler) and bowler_wkt (wicket credited to "
               "the bowler).",
    "v_latest_team": "Each player's most recent team in 2024-26; the dashboard shows players under this team.",
}


def main():
    con = sqlite3.connect(DB)
    os.makedirs(CSV_DIR, exist_ok=True)

    # one CSV per table
    counts = {}
    for name in TABLES:
        cur = con.execute(f"SELECT * FROM {name} ORDER BY rowid")
        header = [d[0] for d in cur.description]
        with open(os.path.join(CSV_DIR, f"{name}.csv"), "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(header)
            n = 0
            for row in cur:
                w.writerow(row)
                n += 1
        counts[name] = n
        assert set(header) == set(ABOUT[name][1]), f"data dictionary out of date for {name}"

    # data dictionary
    lines = ["# Data dictionary", "",
             "`ipl.db` is a SQLite database of every ball bowled in the IPL 2024, 2025 and 2026 seasons. "
             "Ball-by-ball records come from [Cricsheet](https://cricsheet.org); fixtures, squads and player "
             "bowling styles from [CricketData.org](https://cricketdata.org).", "",
             "The same tables are in `csv/`, one file per table, and the table definitions are in `schema.sql`. "
             "Run `python export_data.py` from the project folder to write them again from the database.", "",
             "The raw, non-normalized source files are in `raw/`. `python build_database.py` flattens them into first normal form "
             "(`interim/`), then normalizes them to 3NF in SQL (`schema.sql`, then `normalize.sql`) to rebuild `ipl.db`.", "",
             "| Table | Rows | Contents |", "|---|---:|---|"]
    lines += [f"| `{t}` | {counts[t]:,} | {ABOUT[t][0]} |" for t in TABLES]
    lines += ["", "Keys ending in `_id` link tables: for example `deliveries.bowler_id` is a `players.player_id`.", ""]
    for t in TABLES:
        info = con.execute(f"PRAGMA table_info({t})").fetchall()
        lines += [f"## {t}", "", ABOUT[t][0], "", "| Column | Type | Meaning |", "|---|---|---|"]
        lines += [f"| `{c[1]}` | {c[2] or ''} | {ABOUT[t][1][c[1]]} |" for c in info]
        lines.append("")
    lines += ["## Views", "", "Saved queries in the database, used by every analysis so that each one counts "
              "a wide, a no-ball or a run-out the same way.", ""]
    lines += [f"- `{v}`: {d}" for v, d in VIEWS.items()]
    lines.append("")
    with open(os.path.join(HERE, "data", "README.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    con.close()
    print(f"wrote data/README.md and {len(TABLES)} CSV files in data/csv/")
    for t in TABLES:
        print(f"  {t:<15} {counts[t]:>7,} rows")


if __name__ == "__main__":
    main()
