-- Third normal form, done in SQL.
--
-- build_database.py loads the first-normal-form files (data/interim/*_1nf.csv) and the raw CricketData.org
-- files into staging tables (stg_*), runs schema.sql to create the empty 3NF tables, then runs this file.
-- Each statement below removes one kind of repeated fact from the flat data by moving it into its own table,
-- and the joins look up the new keys. Surrogate keys are numbered in the order each item first appears in
-- the source files (rowid order), so every rebuild gives the same IDs.
--
-- Staging tables (one row per line of the source file, in file order):
--   stg_balls     deliveries_1nf.csv   one row per ball, match and player facts repeated on every ball
--   stg_xi        lineups_1nf.csv      one row per player in each playing XI
--   stg_matches   matches_1nf.csv      one row per Cricsheet match: the match's info block, flattened
--   stg_fixtures  fixtures_1nf.csv     CricketData.org fixture list, venue split into ground and city
--   stg_profiles  cricketdata_players.csv
--   stg_fixes     manual_fixes.csv

-- ---------------------------------------------------------------- lookup tables

-- year -> series ID: one row per season of the fixture list
INSERT INTO seasons (season_id, year, api_series_id)
SELECT ROW_NUMBER() OVER (ORDER BY MIN(rowid)), season, MIN(api_series_id)
FROM stg_fixtures
GROUP BY season;

-- team name -> short name: every team named in the fixture list (home side first, then away side)
INSERT INTO teams (team_id, name, short_name)
WITH named AS (
    SELECT rowid * 2 AS pos, team1 AS name, team1_short AS short_name FROM stg_fixtures
    UNION ALL
    SELECT rowid * 2 + 1, team2, team2_short FROM stg_fixtures
)
SELECT ROW_NUMBER() OVER (ORDER BY MIN(pos)), name, MIN(short_name)
FROM named
GROUP BY name;

-- ground -> city
INSERT INTO venues (venue_id, name, city)
SELECT ROW_NUMBER() OVER (ORDER BY MIN(rowid)), venue_name, venue_city
FROM stg_fixtures
GROUP BY venue_name, venue_city;

-- over -> phase, stored once as over ranges
INSERT INTO phases (phase_id, phase_name, first_over, last_over) VALUES
    (1, 'Powerplay', 1, 6),
    (2, 'Middle', 7, 15),
    (3, 'Death', 16, 20);

-- bowling style -> pace or spin. A player's style is the profile's, unless manual_fixes.csv supplies one.
INSERT INTO bowling_styles (bowling_style_id, style_name, pace_or_spin)
WITH styles AS (
    SELECT p.rowid AS pos, COALESCE(f.value, p.bowling_style) AS style_name
    FROM stg_profiles p
    LEFT JOIN stg_fixes f ON f.cricsheet_id = p.cricsheet_id AND f.field = 'bowling_style'
)
SELECT ROW_NUMBER() OVER (ORDER BY MIN(pos)), style_name,
       CASE WHEN style_name LIKE '%offbreak%' OR style_name LIKE '%legbreak%'
              OR style_name LIKE '%orthodox%' OR style_name LIKE '%wrist%'
            THEN 'spin' ELSE 'pace' END
FROM styles
WHERE style_name IS NOT NULL
GROUP BY style_name;

-- ---------------------------------------------------------------- players

-- player -> name, batting hand, bowling style. cricsheet_name is the first spelling Cricsheet uses for the
-- player: playing XIs first, then the batter, non-striker, bowler and player out of each ball in order.
INSERT INTO players (player_id, full_name, cricsheet_id, cricsheet_name, api_player_id, batting_hand,
                     bowling_style_id)
WITH spellings AS (
    SELECT rowid AS pos, player_cricsheet_id AS cricsheet_id, player AS name FROM stg_xi
    UNION ALL SELECT 10000000 + rowid * 4,     batter_cricsheet_id,      batter      FROM stg_balls
    UNION ALL SELECT 10000000 + rowid * 4 + 1, non_striker_cricsheet_id, non_striker FROM stg_balls
    UNION ALL SELECT 10000000 + rowid * 4 + 2, bowler_cricsheet_id,      bowler      FROM stg_balls
    UNION ALL SELECT 10000000 + rowid * 4 + 3, player_out_cricsheet_id,  player_out  FROM stg_balls
              WHERE player_out_cricsheet_id IS NOT NULL
),
first_spelling AS (
    SELECT cricsheet_id, name
    FROM (SELECT cricsheet_id, name, ROW_NUMBER() OVER (PARTITION BY cricsheet_id ORDER BY pos) AS rn
          FROM spellings)
    WHERE rn = 1
)
SELECT p.rowid, p.full_name, p.cricsheet_id, s.name, p.api_player_id, p.batting_hand, bs.bowling_style_id
FROM stg_profiles p
LEFT JOIN first_spelling s ON s.cricsheet_id = p.cricsheet_id
LEFT JOIN stg_fixes f ON f.cricsheet_id = p.cricsheet_id AND f.field = 'bowling_style'
LEFT JOIN bowling_styles bs ON bs.style_name = COALESCE(f.value, p.bowling_style)
ORDER BY p.rowid;

-- ---------------------------------------------------------------- matches

-- match -> season, date, venue, teams, toss, result. Every fixture is a match; a fixture is linked to its
-- Cricsheet record by the date and the two teams (in either order). The four fixtures with no Cricsheet
-- record were abandoned, so they get the fixture list's facts and the result 'no result'.
INSERT INTO matches (match_id, season_id, api_match_id, cricsheet_id, match_date, stage, match_number, venue_id,
                     team1_id, team2_id, toss_winner_id, toss_decision, result, winner_id, win_by_runs,
                     win_by_wickets, method)
SELECT f.rowid, s.season_id, f.api_match_id, m.cricsheet_match_id, f.match_date,
       COALESCE(m.stage, 'League'),
       CASE WHEN m.cricsheet_match_id IS NULL THEN f.match_number ELSE m.match_number END,
       v.venue_id, t1.team_id, t2.team_id, tw.team_id, m.toss_decision,
       CASE WHEN m.cricsheet_match_id IS NULL THEN 'no result'
            WHEN m.outcome_winner IS NOT NULL THEN 'win'
            ELSE m.outcome_result END,
       w.team_id,                                      -- a tie's winner is the super-over winner
       m.win_by_runs, m.win_by_wickets, m.method
FROM stg_fixtures f
JOIN seasons s ON s.year = f.season
JOIN venues v ON v.name = f.venue_name AND v.city = f.venue_city
JOIN teams t1 ON t1.name = f.team1
JOIN teams t2 ON t2.name = f.team2
LEFT JOIN stg_matches m ON m.match_date = f.match_date
     AND ((m.team1 = f.team1 AND m.team2 = f.team2) OR (m.team1 = f.team2 AND m.team2 = f.team1))
LEFT JOIN teams tw ON tw.name = m.toss_winner
LEFT JOIN teams w ON w.name = COALESCE(m.outcome_winner, m.outcome_eliminator)
ORDER BY f.rowid;

-- (match, player) -> team
INSERT INTO lineups (match_id, player_id, team_id)
SELECT mt.match_id, p.player_id, t.team_id
FROM stg_xi x
JOIN matches mt ON mt.cricsheet_id = x.cricsheet_match_id
JOIN players p ON p.cricsheet_id = x.player_cricsheet_id
JOIN teams t ON t.name = x.team
ORDER BY x.rowid;

-- (match, innings number) -> batting and bowling team
INSERT INTO innings (innings_id, match_id, innings_no, batting_team_id, bowling_team_id)
SELECT ROW_NUMBER() OVER (ORDER BY MIN(b.rowid)), mt.match_id, b.innings_no, bt.team_id, wt.team_id
FROM stg_balls b
JOIN matches mt ON mt.cricsheet_id = b.cricsheet_match_id
JOIN teams bt ON bt.name = b.batting_team
JOIN teams wt ON wt.name = b.bowling_team
GROUP BY b.cricsheet_match_id, b.innings_no;

-- ---------------------------------------------------------------- balls

-- ball -> innings, over, batter, non-striker, bowler, runs off the bat
INSERT INTO deliveries (delivery_id, innings_id, over_no, ball_seq, batter_id, non_striker_id, bowler_id,
                        batter_runs)
SELECT b.rowid, i.innings_id, b.over_no, b.ball_seq, pb.player_id, pn.player_id, pw.player_id, b.batter_runs
FROM stg_balls b
JOIN matches mt ON mt.cricsheet_id = b.cricsheet_match_id
JOIN innings i ON i.match_id = mt.match_id AND i.innings_no = b.innings_no
JOIN players pb ON pb.cricsheet_id = b.batter_cricsheet_id
JOIN players pn ON pn.cricsheet_id = b.non_striker_cricsheet_id
JOIN players pw ON pw.cricsheet_id = b.bowler_cricsheet_id
ORDER BY b.rowid;

-- (ball, kind of extra) -> runs: the five extras columns become rows, one per kind a ball actually has
INSERT INTO delivery_extras (delivery_id, extra_type, runs)
SELECT delivery_id, extra_type, runs FROM (
    SELECT rowid AS delivery_id, 1 AS k, 'wides' AS extra_type, extras_wides AS runs FROM stg_balls
     WHERE extras_wides > 0
    UNION ALL SELECT rowid, 2, 'noballs', extras_noballs FROM stg_balls WHERE extras_noballs > 0
    UNION ALL SELECT rowid, 3, 'byes', extras_byes FROM stg_balls WHERE extras_byes > 0
    UNION ALL SELECT rowid, 4, 'legbyes', extras_legbyes FROM stg_balls WHERE extras_legbyes > 0
    UNION ALL SELECT rowid, 5, 'penalty', extras_penalty FROM stg_balls WHERE extras_penalty > 0)
ORDER BY delivery_id, k;

-- (ball, player out) -> kind of dismissal
INSERT INTO wickets (delivery_id, player_out_id, kind)
SELECT b.rowid, p.player_id, b.wicket_kind
FROM stg_balls b
JOIN players p ON p.cricsheet_id = b.player_out_cricsheet_id
WHERE b.wicket_kind IS NOT NULL
ORDER BY b.rowid;
