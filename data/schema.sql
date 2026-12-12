-- Schema of data/ipl.db: every table, index and view.
-- Written by export_data.py from the database itself.

CREATE TABLE seasons (
    season_id      INTEGER PRIMARY KEY,
    year           INTEGER NOT NULL UNIQUE,
    api_series_id  TEXT UNIQUE
);

CREATE TABLE teams (
    team_id     INTEGER PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    short_name  TEXT
);

CREATE TABLE venues (
    venue_id  INTEGER PRIMARY KEY,
    name      TEXT NOT NULL UNIQUE,
    city      TEXT
);

CREATE TABLE phases (
    phase_id    INTEGER PRIMARY KEY,
    phase_name  TEXT NOT NULL UNIQUE,
    first_over  INTEGER NOT NULL,
    last_over   INTEGER NOT NULL
);

CREATE TABLE bowling_styles (
    bowling_style_id  INTEGER PRIMARY KEY,
    style_name        TEXT NOT NULL UNIQUE,
    pace_or_spin      TEXT CHECK (pace_or_spin IN ('pace', 'spin'))
);

CREATE TABLE players (
    player_id         INTEGER PRIMARY KEY,
    full_name         TEXT NOT NULL,
    cricsheet_name    TEXT,
    cricsheet_id      TEXT UNIQUE,
    api_player_id     TEXT UNIQUE,
    batting_hand      TEXT,
    bowling_style_id  INTEGER REFERENCES bowling_styles(bowling_style_id)
);

CREATE TABLE matches (
    match_id         INTEGER PRIMARY KEY,
    season_id        INTEGER NOT NULL REFERENCES seasons(season_id),
    api_match_id     TEXT UNIQUE,
    cricsheet_id     TEXT UNIQUE,
    match_date       TEXT NOT NULL,
    match_name       TEXT,
    venue_id         INTEGER REFERENCES venues(venue_id),
    team1_id         INTEGER NOT NULL REFERENCES teams(team_id),
    team2_id         INTEGER NOT NULL REFERENCES teams(team_id),
    toss_winner_id   INTEGER REFERENCES teams(team_id),
    toss_decision    TEXT,
    winner_id        INTEGER REFERENCES teams(team_id),
    result_text      TEXT
);

CREATE TABLE lineups (
    match_id   INTEGER NOT NULL REFERENCES matches(match_id),
    team_id    INTEGER NOT NULL REFERENCES teams(team_id),
    player_id  INTEGER NOT NULL REFERENCES players(player_id),
    PRIMARY KEY (match_id, player_id)
);

CREATE TABLE innings (
    innings_id       INTEGER PRIMARY KEY,
    match_id         INTEGER NOT NULL REFERENCES matches(match_id),
    innings_no       INTEGER NOT NULL,
    batting_team_id  INTEGER NOT NULL REFERENCES teams(team_id),
    bowling_team_id  INTEGER NOT NULL REFERENCES teams(team_id),
    UNIQUE (match_id, innings_no)
);

CREATE TABLE deliveries (
    delivery_id     INTEGER PRIMARY KEY,
    innings_id      INTEGER NOT NULL REFERENCES innings(innings_id),
    over_no         INTEGER NOT NULL,      -- 1 to 20
    ball_seq        INTEGER NOT NULL,      -- order inside the over, extras included
    batter_id       INTEGER NOT NULL REFERENCES players(player_id),
    non_striker_id  INTEGER REFERENCES players(player_id),
    bowler_id       INTEGER NOT NULL REFERENCES players(player_id),
    batter_runs     INTEGER NOT NULL DEFAULT 0,
    extra_runs      INTEGER NOT NULL DEFAULT 0,
    extra_type      TEXT,                  -- wides / noballs / byes / legbyes / penalty
    is_wicket       INTEGER NOT NULL DEFAULT 0,
    wicket_kind     TEXT,
    player_out_id   INTEGER REFERENCES players(player_id),
    UNIQUE (innings_id, over_no, ball_seq)
);

CREATE INDEX idx_deliv_batter ON deliveries(batter_id);

CREATE INDEX idx_deliv_bowler ON deliveries(bowler_id);

CREATE INDEX idx_innings_match ON innings(match_id);

CREATE VIEW v_balls AS
SELECT d.delivery_id, d.innings_id, i.match_id, s.year, m.venue_id, i.innings_no,
       i.batting_team_id, i.bowling_team_id, d.over_no, ph.phase_id, ph.phase_name,
       d.batter_id, d.bowler_id, d.batter_runs, d.extra_runs, d.extra_type,
       d.is_wicket, d.wicket_kind, d.player_out_id,
       bs.pace_or_spin AS bowler_type,
       d.batter_runs + d.extra_runs AS total_runs,
       CASE WHEN d.extra_type IN ('wides', 'noballs') THEN 0 ELSE 1 END AS legal,
       CASE WHEN d.extra_type = 'wides' THEN 0 ELSE 1 END AS faced,
       d.batter_runs + CASE WHEN d.extra_type IN ('wides', 'noballs') THEN d.extra_runs ELSE 0 END AS bowler_runs,
       CASE WHEN d.is_wicket = 1
             AND d.wicket_kind NOT IN ('run out', 'retired hurt', 'retired out', 'obstructing the field')
            THEN 1 ELSE 0 END AS bowler_wkt
FROM deliveries d
JOIN innings i  ON i.innings_id = d.innings_id
JOIN matches m  ON m.match_id = i.match_id
JOIN seasons s  ON s.season_id = m.season_id
JOIN phases ph  ON d.over_no BETWEEN ph.first_over AND ph.last_over
JOIN players bw ON bw.player_id = d.bowler_id
LEFT JOIN bowling_styles bs ON bs.bowling_style_id = bw.bowling_style_id;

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

