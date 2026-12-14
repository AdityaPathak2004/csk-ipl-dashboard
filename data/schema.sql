-- Schema of data/ipl.db, in Third Normal Form (3NF).
-- build_database.py runs this file on an empty database, then data/normalize.sql fills the tables from the
-- first-normal-form staging tables.
--
-- Most tables have a single-column surrogate key; the three with a two-column key (lineups, delivery_extras,
-- wickets) have one non-key column, which depends on the whole key. So no column depends on part of a key
-- (2NF), and every non-key column describes only its own row's entity (3NF). Facts that belong to another
-- entity live in that entity's table and are reached through a foreign key: a venue's city is in venues, a
-- player's bowling style in players, whether a style is pace or spin in bowling_styles.

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------- lookup tables

CREATE TABLE seasons (
    season_id      INTEGER PRIMARY KEY,
    year           INTEGER NOT NULL UNIQUE,
    api_series_id  TEXT UNIQUE                      -- CricketData.org series ID
);

CREATE TABLE teams (
    team_id     INTEGER PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    short_name  TEXT NOT NULL UNIQUE                -- CSK, MI, RCB, ...
);

CREATE TABLE venues (
    venue_id  INTEGER PRIMARY KEY,
    name      TEXT NOT NULL,                        -- ground name without the city
    city      TEXT NOT NULL,
    UNIQUE (name, city)
);

CREATE TABLE phases (
    phase_id    INTEGER PRIMARY KEY,
    phase_name  TEXT NOT NULL UNIQUE,               -- Powerplay, Middle, Death
    first_over  INTEGER NOT NULL,
    last_over   INTEGER NOT NULL,
    CHECK (first_over BETWEEN 1 AND 20 AND last_over BETWEEN first_over AND 20)
);

CREATE TABLE bowling_styles (
    bowling_style_id  INTEGER PRIMARY KEY,
    style_name        TEXT NOT NULL UNIQUE,         -- e.g. Right-arm offbreak
    pace_or_spin      TEXT NOT NULL CHECK (pace_or_spin IN ('pace', 'spin'))
);

CREATE TABLE players (
    player_id         INTEGER PRIMARY KEY,
    full_name         TEXT NOT NULL,
    cricsheet_id      TEXT NOT NULL UNIQUE,         -- Cricsheet player ID
    cricsheet_name    TEXT NOT NULL,                -- name as written in Cricsheet ball-by-ball data
    api_player_id     TEXT UNIQUE,                  -- CricketData.org player ID
    batting_hand      TEXT CHECK (batting_hand IN ('Right', 'Left')),
    bowling_style_id  INTEGER REFERENCES bowling_styles (bowling_style_id)
);

-- ---------------------------------------------------------------- matches and who played

CREATE TABLE matches (
    match_id        INTEGER PRIMARY KEY,
    season_id       INTEGER NOT NULL REFERENCES seasons (season_id),
    api_match_id    TEXT UNIQUE,                    -- CricketData.org match ID
    cricsheet_id    TEXT UNIQUE,                    -- Cricsheet match ID; empty when no ball-by-ball record exists
    match_date      TEXT NOT NULL,                  -- YYYY-MM-DD
    stage           TEXT NOT NULL,                  -- League, Qualifier 1, Eliminator, Qualifier 2, Final
    match_number    INTEGER,                        -- league match number; empty for play-offs
    venue_id        INTEGER NOT NULL REFERENCES venues (venue_id),
    team1_id        INTEGER NOT NULL REFERENCES teams (team_id),
    team2_id        INTEGER NOT NULL REFERENCES teams (team_id),
    toss_winner_id  INTEGER REFERENCES teams (team_id),
    toss_decision   TEXT CHECK (toss_decision IN ('bat', 'field')),
    result          TEXT NOT NULL CHECK (result IN ('win', 'tie', 'no result')),
    winner_id       INTEGER REFERENCES teams (team_id),   -- for a tie, the team that won the super over
    win_by_runs     INTEGER,
    win_by_wickets  INTEGER,
    method          TEXT,                           -- e.g. D/L for a rain-adjusted result
    CHECK (team1_id <> team2_id)
);

CREATE TABLE lineups (                              -- the playing XI (plus impact substitute) of each team
    match_id   INTEGER NOT NULL REFERENCES matches (match_id),
    player_id  INTEGER NOT NULL REFERENCES players (player_id),
    team_id    INTEGER NOT NULL REFERENCES teams (team_id),
    PRIMARY KEY (match_id, player_id)
);

-- ---------------------------------------------------------------- ball by ball

CREATE TABLE innings (
    innings_id       INTEGER PRIMARY KEY,
    match_id         INTEGER NOT NULL REFERENCES matches (match_id),
    innings_no       INTEGER NOT NULL CHECK (innings_no IN (1, 2)),
    batting_team_id  INTEGER NOT NULL REFERENCES teams (team_id),
    bowling_team_id  INTEGER NOT NULL REFERENCES teams (team_id),
    UNIQUE (match_id, innings_no),
    CHECK (batting_team_id <> bowling_team_id)
);

CREATE TABLE deliveries (
    delivery_id     INTEGER PRIMARY KEY,
    innings_id      INTEGER NOT NULL REFERENCES innings (innings_id),
    over_no         INTEGER NOT NULL CHECK (over_no BETWEEN 1 AND 20),
    ball_seq        INTEGER NOT NULL,               -- order of the ball within the over, wides and no-balls included
    batter_id       INTEGER NOT NULL REFERENCES players (player_id),
    non_striker_id  INTEGER NOT NULL REFERENCES players (player_id),
    bowler_id       INTEGER NOT NULL REFERENCES players (player_id),
    batter_runs     INTEGER NOT NULL DEFAULT 0,     -- runs off the bat
    UNIQUE (innings_id, over_no, ball_seq)
);

CREATE TABLE delivery_extras (                      -- a ball can carry more than one kind of extra (no-ball + byes)
    delivery_id  INTEGER NOT NULL REFERENCES deliveries (delivery_id),
    extra_type   TEXT NOT NULL CHECK (extra_type IN ('wides', 'noballs', 'byes', 'legbyes', 'penalty')),
    runs         INTEGER NOT NULL CHECK (runs > 0),
    PRIMARY KEY (delivery_id, extra_type)
);

CREATE TABLE wickets (
    delivery_id    INTEGER NOT NULL REFERENCES deliveries (delivery_id),
    player_out_id  INTEGER NOT NULL REFERENCES players (player_id),   -- not always the batter on strike
    kind           TEXT NOT NULL,                   -- caught, bowled, run out, ...
    PRIMARY KEY (delivery_id, player_out_id)
);

CREATE INDEX idx_innings_match   ON innings (match_id);
CREATE INDEX idx_deliv_innings   ON deliveries (innings_id);
CREATE INDEX idx_deliv_batter    ON deliveries (batter_id);
CREATE INDEX idx_deliv_bowler    ON deliveries (bowler_id);
CREATE INDEX idx_lineups_player  ON lineups (player_id);

-- ---------------------------------------------------------------- views used by the analysis
-- v_balls joins every delivery to its innings, match, season, phase, extras, wicket and the bowler's
-- pace-or-spin class, and works out the per-ball flags once, so every query counts a wide, a no-ball or a
-- run-out the same way.

CREATE VIEW v_balls AS
WITH x AS (
    SELECT delivery_id,
           SUM(runs) AS extra_runs,
           SUM(CASE WHEN extra_type IN ('wides', 'noballs') THEN runs ELSE 0 END) AS bowler_extras,
           MAX(extra_type = 'wides')   AS is_wide,
           MAX(extra_type = 'noballs') AS is_noball
    FROM delivery_extras
    GROUP BY delivery_id
)
SELECT d.delivery_id, d.innings_id, i.match_id, s.year, m.venue_id, i.innings_no,
       i.batting_team_id, i.bowling_team_id, d.over_no, ph.phase_id, ph.phase_name,
       d.batter_id, d.bowler_id, d.batter_runs,
       COALESCE(x.extra_runs, 0)                                         AS extra_runs,
       CASE WHEN w.delivery_id IS NULL THEN 0 ELSE 1 END                 AS is_wicket,
       w.kind                                                            AS wicket_kind,
       w.player_out_id,
       bs.pace_or_spin                                                   AS bowler_type,
       d.batter_runs + COALESCE(x.extra_runs, 0)                         AS total_runs,
       CASE WHEN COALESCE(x.is_wide, 0) = 1 OR COALESCE(x.is_noball, 0) = 1 THEN 0 ELSE 1 END AS legal,
       CASE WHEN COALESCE(x.is_wide, 0) = 1 THEN 0 ELSE 1 END            AS faced,
       d.batter_runs + COALESCE(x.bowler_extras, 0)                      AS bowler_runs,
       CASE WHEN w.kind IS NOT NULL
             AND w.kind NOT IN ('run out', 'retired hurt', 'retired out', 'obstructing the field')
            THEN 1 ELSE 0 END                                            AS bowler_wkt
FROM deliveries d
JOIN innings i  ON i.innings_id = d.innings_id
JOIN matches m  ON m.match_id = i.match_id
JOIN seasons s  ON s.season_id = m.season_id
JOIN phases ph  ON d.over_no BETWEEN ph.first_over AND ph.last_over
JOIN players bw ON bw.player_id = d.bowler_id
LEFT JOIN bowling_styles bs ON bs.bowling_style_id = bw.bowling_style_id
LEFT JOIN x     ON x.delivery_id = d.delivery_id
LEFT JOIN wickets w ON w.delivery_id = d.delivery_id;

-- each player's most recent team in 2024-26 (the dashboard shows players under this team)
CREATE VIEW v_latest_team AS
SELECT player_id, short_name AS latest_team
FROM (
    SELECT l.player_id, t.short_name,
           ROW_NUMBER() OVER (PARTITION BY l.player_id ORDER BY m.match_date DESC) AS rn
    FROM lineups l
    JOIN matches m ON m.match_id = l.match_id
    JOIN teams t   ON t.team_id = l.team_id
)
WHERE rn = 1;
