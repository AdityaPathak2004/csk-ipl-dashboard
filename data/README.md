# Data dictionary

`ipl.db` is a SQLite database of every ball bowled in the IPL 2024, 2025 and 2026 seasons. Ball-by-ball records come from [Cricsheet](https://cricsheet.org); fixtures, squads and player bowling styles from [CricketData.org](https://cricketdata.org).

The same tables are in `csv/`, one file per table, and the structure is in `schema.sql`. Run `python export_data.py` from the project folder to write them again from the database.

| Table | Rows | Contents |
|---|---:|---|
| `seasons` | 3 | One row per IPL season. |
| `teams` | 10 | The ten IPL franchises. |
| `venues` | 14 | Grounds where matches were played. |
| `phases` | 3 | The three phases of a T20 innings. |
| `bowling_styles` | 10 | Bowling styles, each classed as pace or spin. |
| `players` | 312 | Every player who appeared in a playing XI. |
| `matches` | 223 | One row per fixture. |
| `lineups` | 5,241 | The playing XI of each team in each match. |
| `innings` | 435 | One row per innings. |
| `deliveries` | 51,901 | One row per ball bowled, including wides and no-balls. |

Keys ending in `_id` link tables: for example `deliveries.bowler_id` is a `players.player_id`.

## seasons

One row per IPL season.

| Column | Type | Meaning |
|---|---|---|
| `season_id` | INTEGER | Season key |
| `year` | INTEGER | Season year (2024, 2025, 2026) |
| `api_series_id` | TEXT | CricketData.org series ID |

## teams

The ten IPL franchises.

| Column | Type | Meaning |
|---|---|---|
| `team_id` | INTEGER | Team key |
| `name` | TEXT | Full team name |
| `short_name` | TEXT | Abbreviation used in the dashboard (CSK, MI, RCB, ...) |

## venues

Grounds where matches were played.

| Column | Type | Meaning |
|---|---|---|
| `venue_id` | INTEGER | Venue key |
| `name` | TEXT | Ground name |
| `city` | TEXT | City |

## phases

The three phases of a T20 innings.

| Column | Type | Meaning |
|---|---|---|
| `phase_id` | INTEGER | Phase key |
| `phase_name` | TEXT | Powerplay, Middle or Death |
| `first_over` | INTEGER | First over of the phase (overs are numbered 1 to 20) |
| `last_over` | INTEGER | Last over of the phase |

## bowling_styles

Bowling styles, each classed as pace or spin.

| Column | Type | Meaning |
|---|---|---|
| `bowling_style_id` | INTEGER | Bowling style key |
| `style_name` | TEXT | Style, e.g. Right-arm offbreak |
| `pace_or_spin` | TEXT | pace or spin |

## players

Every player who appeared in a playing XI.

| Column | Type | Meaning |
|---|---|---|
| `player_id` | INTEGER | Player key |
| `full_name` | TEXT | Player's full name |
| `cricsheet_name` | TEXT | Name as written in Cricsheet ball-by-ball data |
| `cricsheet_id` | TEXT | Cricsheet player ID |
| `api_player_id` | TEXT | CricketData.org player ID |
| `batting_hand` | TEXT | Right or Left |
| `bowling_style_id` | INTEGER | Bowling style (bowling_styles); empty for players who do not bowl |

## matches

One row per fixture.

| Column | Type | Meaning |
|---|---|---|
| `match_id` | INTEGER | Match key |
| `season_id` | INTEGER | Season (seasons) |
| `api_match_id` | TEXT | CricketData.org match ID |
| `cricsheet_id` | TEXT | Cricsheet match ID; empty when no ball-by-ball record exists |
| `match_date` | TEXT | Date, YYYY-MM-DD |
| `match_name` | TEXT | Fixture description |
| `venue_id` | INTEGER | Ground (venues) |
| `team1_id` | INTEGER | First team (teams) |
| `team2_id` | INTEGER | Second team (teams) |
| `toss_winner_id` | INTEGER | Team that won the toss (teams) |
| `toss_decision` | TEXT | bat or field |
| `winner_id` | INTEGER | Winning team (teams); empty for no result |
| `result_text` | TEXT | Result as published |

## lineups

The playing XI of each team in each match.

| Column | Type | Meaning |
|---|---|---|
| `match_id` | INTEGER | Match (matches) |
| `team_id` | INTEGER | Team the player played for (teams) |
| `player_id` | INTEGER | Player (players) |

## innings

One row per innings.

| Column | Type | Meaning |
|---|---|---|
| `innings_id` | INTEGER | Innings key |
| `match_id` | INTEGER | Match (matches) |
| `innings_no` | INTEGER | 1 (first innings) or 2 (second innings) |
| `batting_team_id` | INTEGER | Batting team (teams) |
| `bowling_team_id` | INTEGER | Bowling team (teams) |

## deliveries

One row per ball bowled, including wides and no-balls.

| Column | Type | Meaning |
|---|---|---|
| `delivery_id` | INTEGER | Delivery key |
| `innings_id` | INTEGER | Innings (innings) |
| `over_no` | INTEGER | Over, 1 to 20 |
| `ball_seq` | INTEGER | Order of the ball within the over, counting wides and no-balls |
| `batter_id` | INTEGER | Batter on strike (players) |
| `non_striker_id` | INTEGER | Batter at the other end (players) |
| `bowler_id` | INTEGER | Bowler (players) |
| `batter_runs` | INTEGER | Runs off the bat |
| `extra_runs` | INTEGER | Extras on this ball |
| `extra_type` | TEXT | wides, noballs, byes or legbyes; empty when there were no extras |
| `is_wicket` | INTEGER | 1 if a player was out on this ball, else 0 |
| `wicket_kind` | TEXT | How the player was out, e.g. caught, bowled, run out |
| `player_out_id` | INTEGER | Player who was out (players); not always the batter on strike |

## Views

Saved queries in the database, used by every analysis so that each one counts a wide, a no-ball or a run-out the same way.

- `v_balls`: Every delivery joined to its innings, match, season, venue, phase and the bowler's pace-or-spin class, with the per-ball flags the analysis uses: legal (not a wide or no-ball), faced (not a wide), total_runs, bowler_runs (runs charged to the bowler) and bowler_wkt (wicket credited to the bowler).
- `v_latest_team`: Each player's most recent team in 2024-26; the dashboard shows players under this team.
