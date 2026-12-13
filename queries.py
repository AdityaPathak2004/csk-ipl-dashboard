# all the SQL for the 5 questions lives here, so app.py (the dashboard) and run_analysis.py use the exact
# same queries. v_balls and v_latest_team are views stored in data/ipl.db (see data/schema.sql).

import os
import sqlite3
import pandas as pd

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "ipl.db")

MIN_BALLS_BAT = 60     # min balls faced to be ranked (all 3 seasons together)
MIN_BALLS_BOWL = 120   # min legal balls bowled to be ranked (all 3 seasons together)

ALL_SEASONS = "2024-26"

# ---- shared SQL pieces, so every tab uses the same definitions ---------------------------
# season filter: ":season" is "2024", "2025", "2026" or "2024-26" (= all three)
SEASON = f"(:season = '{ALL_SEASONS}' OR CAST(year AS TEXT) = :season)"
# a batter "out": any dismissal (run-outs included) except retired hurt.
# count it against player_out_id, not the striker, so a run-out non-striker is the one who is out.
BATTER_OUT = "is_wicket = 1 AND wicket_kind <> 'retired hurt'"


def get_con():
    return sqlite3.connect(DB_PATH)


def run(sql, con=None, **params):
    # defaults, so callers can leave out the season (all three) and the phase (all overs)
    if ":season" in sql:
        params.setdefault("season", ALL_SEASONS)
    if ":phase" in sql:
        params.setdefault("phase", "All")
    close = con is None
    con = con or get_con()
    df = pd.read_sql_query(sql, con, params=params)
    if close:
        con.close()
    return df


# ------------------------------------------------------------------------------------------
# Q1. which phase does CSK fall furthest behind the rest of the league? (bat + bowl, per season)
#     bat_gap  > 0 means CSK scored faster than the other 9 teams
#     bowl_gap > 0 means CSK gave away fewer runs than the other 9 teams
#     "rest" = every ball the other 9 teams faced/bowled pooled together (not a mean of 9 team rates)
Q1_PHASE_GAPS = f"""
WITH csk AS (SELECT team_id FROM teams WHERE short_name = 'CSK'),
b AS (
    SELECT CAST(year AS TEXT) AS season, * FROM v_balls
    UNION ALL
    SELECT '2024-26' AS season, * FROM v_balls
),
bat AS (
    SELECT season, phase_id, phase_name,
           CASE WHEN batting_team_id = (SELECT team_id FROM csk) THEN 'csk' ELSE 'rest' END AS side,
           SUM(total_runs) * 6.0 / SUM(legal) AS run_rate,
           SUM(CASE WHEN {BATTER_OUT} THEN 1 ELSE 0 END) * 1.0 / COUNT(DISTINCT innings_id) AS wkts_per_inns
    FROM b GROUP BY season, phase_id, side
),
bowl AS (
    SELECT season, phase_id,
           CASE WHEN bowling_team_id = (SELECT team_id FROM csk) THEN 'csk' ELSE 'rest' END AS side,
           SUM(total_runs) * 6.0 / SUM(legal) AS econ,
           SUM(CASE WHEN {BATTER_OUT} THEN 1 ELSE 0 END) * 1.0 / COUNT(DISTINCT innings_id) AS wkts_per_inns
    FROM b GROUP BY season, phase_id, side
)
SELECT c.season, c.phase_id, c.phase_name,
       ROUND(c.run_rate, 2)  AS csk_bat_rr,
       ROUND(r.run_rate, 2)  AS league_bat_rr,
       ROUND(c.run_rate - r.run_rate, 2) AS bat_gap,
       ROUND(c.wkts_per_inns, 2) AS csk_wkts_lost,
       ROUND(r.wkts_per_inns, 2) AS league_wkts_lost,
       ROUND(cb.econ, 2) AS csk_bowl_econ,
       ROUND(rb.econ, 2) AS league_bowl_econ,
       ROUND(rb.econ - cb.econ, 2) AS bowl_gap,
       ROUND(cb.wkts_per_inns, 2) AS csk_wkts_taken,
       ROUND(rb.wkts_per_inns, 2) AS league_wkts_taken,
       ROUND((c.run_rate - r.run_rate) + (rb.econ - cb.econ), 2) AS total_gap
FROM bat c
JOIN bat r   ON r.season = c.season AND r.phase_id = c.phase_id AND r.side = 'rest'
JOIN bowl cb ON cb.season = c.season AND cb.phase_id = c.phase_id AND cb.side = 'csk'
JOIN bowl rb ON rb.season = c.season AND rb.phase_id = c.phase_id AND rb.side = 'rest'
WHERE c.side = 'csk'
ORDER BY c.season, c.phase_id
"""

# Q1 (header strip). CSK's batting over by over: run rate vs the rest of the league, 2024-26
Q1_OVER_GAPS = """
WITH csk AS (SELECT team_id FROM teams WHERE short_name = 'CSK')
SELECT over_no, phase_name,
       ROUND(SUM(CASE WHEN batting_team_id = (SELECT team_id FROM csk) THEN total_runs END) * 6.0
             / SUM(CASE WHEN batting_team_id = (SELECT team_id FROM csk) THEN legal END), 2) AS csk_rr,
       ROUND(SUM(CASE WHEN batting_team_id <> (SELECT team_id FROM csk) THEN total_runs END) * 6.0
             / SUM(CASE WHEN batting_team_id <> (SELECT team_id FROM csk) THEN legal END), 2) AS league_rr
FROM v_balls
GROUP BY over_no
ORDER BY over_no
"""

# ------------------------------------------------------------------------------------------
# Q1b. middle overs (7-15) - CSK vs the rest of the league, split by pace and spin
Q1B_MIDDLE_BY_TYPE = f"""
WITH csk AS (SELECT team_id FROM teams WHERE short_name = 'CSK'),
m AS (SELECT * FROM v_balls WHERE phase_name = 'Middle' AND bowler_type IS NOT NULL AND {SEASON})
SELECT CASE WHEN batting_team_id = (SELECT team_id FROM csk) THEN 'CSK' ELSE 'Rest of league' END AS batters,
       bowler_type,
       SUM(faced) AS balls,
       SUM(batter_runs) AS runs,
       SUM(CASE WHEN {BATTER_OUT} THEN 1 ELSE 0 END) AS outs,
       ROUND(SUM(batter_runs) * 100.0 / SUM(faced), 1) AS strike_rate,
       ROUND(SUM(faced) * 1.0 / NULLIF(SUM(CASE WHEN {BATTER_OUT} THEN 1 ELSE 0 END), 0), 1) AS balls_per_out,
       ROUND(100.0 * SUM(CASE WHEN faced = 1 AND batter_runs = 0 THEN 1 ELSE 0 END) / SUM(faced), 1) AS dot_pct,
       ROUND(100.0 * SUM(CASE WHEN batter_runs IN (4, 6) THEN 1 ELSE 0 END) / SUM(faced), 1) AS boundary_pct
FROM m
GROUP BY batters, bowler_type
ORDER BY bowler_type, batters
"""

# Q1b. every CSK batter against spin in the middle overs, compared with the rest of the league
Q1B_CSK_VS_SPIN = f"""
WITH csk AS (SELECT team_id FROM teams WHERE short_name = 'CSK'),
m AS (SELECT * FROM v_balls WHERE phase_name = 'Middle' AND bowler_type = 'spin' AND {SEASON}),
lg AS (
    SELECT SUM(batter_runs) * 100.0 / SUM(faced) AS lg_sr
    FROM m WHERE batting_team_id <> (SELECT team_id FROM csk)
),
bat AS (
    SELECT batter_id AS player_id, SUM(faced) AS balls, SUM(batter_runs) AS runs,
           SUM(CASE WHEN faced = 1 AND batter_runs = 0 THEN 1 ELSE 0 END) AS dots,
           SUM(CASE WHEN batter_runs IN (4, 6) THEN 1 ELSE 0 END) AS boundaries
    FROM m WHERE batting_team_id = (SELECT team_id FROM csk)
    GROUP BY batter_id
),
outs AS (
    SELECT player_out_id AS player_id, COUNT(*) AS outs
    FROM m WHERE batting_team_id = (SELECT team_id FROM csk) AND {BATTER_OUT}
    GROUP BY player_out_id
)
SELECT p.full_name AS batter, p.batting_hand,
       b.balls, b.runs, COALESCE(o.outs, 0) AS outs,
       ROUND(b.runs * 100.0 / b.balls, 1) AS strike_rate,
       ROUND(b.runs * 100.0 / b.balls - (SELECT lg_sr FROM lg), 1) AS sr_vs_league,
       ROUND(b.balls * 1.0 / NULLIF(o.outs, 0), 1) AS balls_per_out,
       ROUND(b.dots * 100.0 / b.balls, 1) AS dot_pct,
       ROUND(b.boundaries * 100.0 / b.balls, 1) AS boundary_pct
FROM bat b
JOIN players p ON p.player_id = b.player_id
LEFT JOIN outs o ON o.player_id = b.player_id
WHERE b.balls >= :min_balls
ORDER BY b.balls DESC, batter
"""

# ------------------------------------------------------------------------------------------
# Q2. death over (16-20) finishers - high strike rate but don't get out too much
#     "gets_out_less" = 1 when balls per dismissal is better than the league death average
Q2_DEATH_BATTERS = f"""
WITH death AS (SELECT * FROM v_balls WHERE phase_name = 'Death' AND {SEASON}),
bat AS (
    SELECT batter_id AS player_id,
           SUM(batter_runs) AS runs,
           SUM(faced) AS balls,
           SUM(CASE WHEN batter_runs IN (4, 6) THEN 1 ELSE 0 END) AS boundaries,
           SUM(CASE WHEN faced = 1 AND batter_runs = 0 THEN 1 ELSE 0 END) AS dots
    FROM death GROUP BY batter_id
),
outs AS (
    SELECT player_out_id AS player_id, COUNT(*) AS outs
    FROM death WHERE {BATTER_OUT}
    GROUP BY player_out_id
),
lg AS (
    SELECT SUM(faced) * 1.0 / (SELECT COUNT(*) FROM death WHERE {BATTER_OUT})
           AS lg_balls_per_out,
           SUM(batter_runs) * 100.0 / SUM(faced) AS lg_sr
    FROM death
)
SELECT p.full_name AS batter, t.latest_team AS team, p.batting_hand,
       b.runs, b.balls, COALESCE(o.outs, 0) AS outs,
       ROUND(b.runs * 100.0 / b.balls, 1) AS strike_rate,
       ROUND(b.balls * 1.0 / NULLIF(o.outs, 0), 1) AS balls_per_out,
       ROUND(b.boundaries * 100.0 / b.balls, 1) AS boundary_pct,
       ROUND(b.dots * 100.0 / b.balls, 1) AS dot_pct,
       ROUND((SELECT lg_sr FROM lg), 1) AS league_sr,
       ROUND((SELECT lg_balls_per_out FROM lg), 1) AS league_balls_per_out,
       CASE WHEN o.outs IS NULL OR b.balls * 1.0 / o.outs >= (SELECT lg_balls_per_out FROM lg)
            THEN 1 ELSE 0 END AS gets_out_less
FROM bat b
JOIN players p ON p.player_id = b.player_id
LEFT JOIN outs o ON o.player_id = b.player_id
LEFT JOIN v_latest_team t ON t.player_id = b.player_id
WHERE b.balls >= :min_balls
ORDER BY strike_rate DESC, batter
"""

# ------------------------------------------------------------------------------------------
# Q3. powerplay (1-6) bowlers - cheap, lots of dots, and still take wickets
#     overall_rank = average of the economy rank, dot % rank and wicket rate rank (lower = better)
Q3_POWERPLAY_BOWLERS = f"""
WITH pp AS (SELECT * FROM v_balls WHERE phase_name = 'Powerplay' AND {SEASON}),
b AS (
    SELECT bowler_id AS player_id,
           SUM(legal) AS balls,
           SUM(bowler_runs) AS runs,
           SUM(bowler_wkt) AS wkts,
           SUM(CASE WHEN legal = 1 AND bowler_runs = 0 THEN 1 ELSE 0 END) AS dots,
           COUNT(DISTINCT match_id) AS matches
    FROM pp GROUP BY bowler_id
),
q AS (
    SELECT b.*,
           b.runs * 6.0 / b.balls AS econ,
           b.dots * 100.0 / b.balls AS dot_pct,
           b.wkts * 24.0 / b.balls AS wkts_per_4ov
    FROM b WHERE b.balls >= :min_balls
),
ranked AS (
    SELECT q.*,
           RANK() OVER (ORDER BY econ ASC) AS econ_rank,
           RANK() OVER (ORDER BY dot_pct DESC) AS dot_rank,
           RANK() OVER (ORDER BY wkts_per_4ov DESC) AS wkt_rank
    FROM q
)
SELECT p.full_name AS bowler, t.latest_team AS team, bs.style_name AS style, bs.pace_or_spin,
       r.matches, ROUND(r.balls / 6.0, 1) AS overs, r.runs, r.wkts,
       ROUND(r.econ, 2) AS economy,
       ROUND(r.dot_pct, 1) AS dot_pct,
       ROUND(r.wkts_per_4ov, 2) AS wkts_per_4_overs,
       ROUND(r.balls * 1.0 / NULLIF(r.wkts, 0), 1) AS balls_per_wkt,
       r.econ_rank, r.dot_rank, r.wkt_rank,
       ROUND((r.econ_rank + r.dot_rank + r.wkt_rank) / 3.0, 1) AS overall_rank
FROM ranked r
JOIN players p ON p.player_id = r.player_id
LEFT JOIN bowling_styles bs ON bs.bowling_style_id = p.bowling_style_id
LEFT JOIN v_latest_team t ON t.player_id = r.player_id
ORDER BY overall_rank, economy, bowler
"""

# ------------------------------------------------------------------------------------------
# Q4a. how much does each team lean on its top 1-2 players in each phase?
#      (done for every team so CSK can be compared to the others)
Q4_DEPENDENCE = """
WITH bat AS (
    SELECT year, batting_team_id AS team_id, phase_id, phase_name, batter_id AS player_id,
           SUM(batter_runs) AS amount
    FROM v_balls GROUP BY year, batting_team_id, phase_id, batter_id
),
bowl AS (
    SELECT year, bowling_team_id AS team_id, phase_id, phase_name, bowler_id AS player_id,
           SUM(bowler_wkt) AS amount
    FROM v_balls GROUP BY year, bowling_team_id, phase_id, bowler_id
),
both_ AS (
    SELECT 'runs' AS what, * FROM bat
    UNION ALL
    SELECT 'wickets' AS what, * FROM bowl
),
r AS (
    SELECT b.*,
           ROW_NUMBER() OVER (PARTITION BY what, year, team_id, phase_id
                              ORDER BY amount DESC, pl.full_name) AS rn,   -- ties go to the first name A-Z
           SUM(amount) OVER (PARTITION BY what, year, team_id, phase_id) AS team_total
    FROM both_ b
    JOIN players pl ON pl.player_id = b.player_id
)
SELECT r.what, r.year, t.short_name AS team, r.phase_id, r.phase_name,
       MAX(CASE WHEN rn = 1 THEN p.full_name END) AS top1,
       MAX(CASE WHEN rn = 2 THEN p.full_name END) AS top2,
       ROUND(100.0 * SUM(CASE WHEN rn = 1 THEN amount ELSE 0 END) / MAX(team_total), 1) AS top1_share,
       ROUND(100.0 * SUM(CASE WHEN rn <= 2 THEN amount ELSE 0 END) / MAX(team_total), 1) AS top2_share,
       MAX(team_total) AS team_total
FROM r
JOIN teams t ON t.team_id = r.team_id
JOIN players p ON p.player_id = r.player_id
GROUP BY r.what, r.year, r.team_id, r.phase_id
ORDER BY r.what, r.year, t.short_name, r.phase_id
"""

# Q4b. CSK's record with and without its key players
#      key players = CSK's top 2 run getters + top 2 wicket takers in any phase in any season.
#      "without" only counts seasons where the player actually played for CSK,
#      otherwise e.g. Noor Ahmad would look "missing" for all of 2024 when he wasn't even in the team
Q4_WITH_WITHOUT = """
WITH csk AS (SELECT team_id FROM teams WHERE short_name = 'CSK'),
csk_matches AS (
    SELECT match_id, season_id, winner_id
    FROM matches
    WHERE (team1_id = (SELECT team_id FROM csk) OR team2_id = (SELECT team_id FROM csk))
      AND winner_id IS NOT NULL AND cricsheet_id IS NOT NULL
),
bat AS (
    SELECT year, phase_id, batter_id AS player_id, SUM(batter_runs) AS amt
    FROM v_balls WHERE batting_team_id = (SELECT team_id FROM csk)
    GROUP BY year, phase_id, batter_id
),
bowl AS (
    SELECT year, phase_id, bowler_id AS player_id, SUM(bowler_wkt) AS amt
    FROM v_balls WHERE bowling_team_id = (SELECT team_id FROM csk)
    GROUP BY year, phase_id, bowler_id
),
key_raw AS (
    SELECT player_id, 'batter' AS role FROM (
        SELECT b.player_id, ROW_NUMBER() OVER (PARTITION BY year, phase_id ORDER BY amt DESC, pl.full_name) AS rn
        FROM bat b JOIN players pl ON pl.player_id = b.player_id
    ) WHERE rn <= 2
    UNION
    SELECT player_id, 'bowler' AS role FROM (
        SELECT b.player_id, ROW_NUMBER() OVER (PARTITION BY year, phase_id ORDER BY amt DESC, pl.full_name) AS rn
        FROM bowl b JOIN players pl ON pl.player_id = b.player_id
    ) WHERE rn <= 2
),
-- one row per player (Jadeja shows up as both batter and bowler)
key_players AS (
    SELECT player_id, GROUP_CONCAT(role, ' + ') AS role FROM key_raw GROUP BY player_id
),
player_seasons AS (
    SELECT DISTINCT l.player_id, cm.season_id
    FROM lineups l JOIN csk_matches cm ON cm.match_id = l.match_id
    WHERE l.team_id = (SELECT team_id FROM csk)
),
grid AS (
    SELECT k.player_id, k.role, cm.match_id,
           CASE WHEN cm.winner_id = (SELECT team_id FROM csk) THEN 1 ELSE 0 END AS csk_won,
           CASE WHEN EXISTS (SELECT 1 FROM lineups l
                             WHERE l.match_id = cm.match_id AND l.player_id = k.player_id
                               AND l.team_id = (SELECT team_id FROM csk))
                THEN 1 ELSE 0 END AS played
    FROM key_players k
    JOIN player_seasons ps ON ps.player_id = k.player_id
    JOIN csk_matches cm ON cm.season_id = ps.season_id
)
SELECT p.full_name AS player, MAX(g.role) AS role,
       SUM(g.played) AS played, SUM(g.played * g.csk_won) AS won_with,
       ROUND(100.0 * SUM(g.played * g.csk_won) / NULLIF(SUM(g.played), 0), 1) AS win_pct_with,
       SUM(1 - g.played) AS missed, SUM((1 - g.played) * g.csk_won) AS won_without,
       ROUND(100.0 * SUM((1 - g.played) * g.csk_won) / NULLIF(SUM(1 - g.played), 0), 1) AS win_pct_without
FROM grid g
JOIN players p ON p.player_id = g.player_id
GROUP BY g.player_id
ORDER BY played DESC, player
"""

# ------------------------------------------------------------------------------------------
# Q5a. at Chepauk: CSK batters vs visiting batters, against pace and against spin
Q5_CHEPAUK = f"""
WITH csk AS (SELECT team_id FROM teams WHERE short_name = 'CSK'),
chep AS (SELECT venue_id FROM venues WHERE name LIKE 'MA Chidambaram%')
SELECT CASE WHEN batting_team_id = (SELECT team_id FROM csk) THEN 'CSK batters' ELSE 'Visiting batters' END AS batters,
       bowler_type,
       SUM(faced) AS balls,
       SUM(batter_runs) AS runs,
       SUM(CASE WHEN {BATTER_OUT} THEN 1 ELSE 0 END) AS outs,
       ROUND(SUM(batter_runs) * 100.0 / SUM(faced), 1) AS strike_rate,
       ROUND(SUM(faced) * 1.0 / NULLIF(SUM(CASE WHEN {BATTER_OUT} THEN 1 ELSE 0 END), 0), 1) AS balls_per_out,
       ROUND(100.0 * SUM(CASE WHEN faced = 1 AND batter_runs = 0 THEN 1 ELSE 0 END) / SUM(faced), 1) AS dot_pct,
       ROUND(100.0 * SUM(CASE WHEN batter_runs IN (4, 6) THEN 1 ELSE 0 END) / SUM(faced), 1) AS boundary_pct
FROM v_balls
WHERE venue_id IN (SELECT venue_id FROM chep) AND bowler_type IS NOT NULL
GROUP BY batters, bowler_type
ORDER BY bowler_type, batters
"""

# context for Q5 - how much spin gets bowled at each ground and how hard it is to score
Q5_VENUE_SPIN = """
SELECT v.name AS venue, v.city,
       COUNT(DISTINCT b.match_id) AS matches,
       ROUND(100.0 * SUM(CASE WHEN bowler_type = 'spin' THEN legal ELSE 0 END) / SUM(legal), 1) AS spin_overs_pct,
       ROUND(SUM(total_runs) * 6.0 / SUM(legal), 2) AS run_rate,
       ROUND(SUM(CASE WHEN bowler_type = 'spin' THEN batter_runs ELSE 0 END) * 100.0
             / SUM(CASE WHEN bowler_type = 'spin' THEN faced ELSE 0 END), 1) AS sr_vs_spin,
       ROUND(SUM(CASE WHEN bowler_type = 'pace' THEN batter_runs ELSE 0 END) * 100.0
             / SUM(CASE WHEN bowler_type = 'pace' THEN faced ELSE 0 END), 1) AS sr_vs_pace
FROM v_balls b JOIN venues v ON v.venue_id = b.venue_id
GROUP BY v.venue_id
HAVING matches >= 5
ORDER BY spin_overs_pct DESC, v.city
"""

# Q5b. best batters in the league against one bowling type (pace or spin)
#      also used by Q1b with :phase = 'Middle'. ":phase" = 'All' means every over.
#      "gets_out_less" works like Q2: batters never dismissed count as getting out less.
Q5_BEST_VS_TYPE = f"""
WITH x AS (SELECT * FROM v_balls
           WHERE bowler_type = :bowl_type AND {SEASON} AND (:phase = 'All' OR phase_name = :phase)),
bat AS (
    SELECT batter_id AS player_id, SUM(faced) AS balls, SUM(batter_runs) AS runs,
           SUM(CASE WHEN faced = 1 AND batter_runs = 0 THEN 1 ELSE 0 END) AS dots,
           SUM(CASE WHEN batter_runs IN (4, 6) THEN 1 ELSE 0 END) AS boundaries
    FROM x GROUP BY batter_id
),
outs AS (
    SELECT player_out_id AS player_id, COUNT(*) AS outs
    FROM x WHERE {BATTER_OUT}
    GROUP BY player_out_id
),
lg AS (SELECT SUM(batter_runs) * 100.0 / SUM(faced) AS lg_sr,
              SUM(faced) * 1.0 / (SELECT COUNT(*) FROM x WHERE {BATTER_OUT}) AS lg_bpo FROM x)
SELECT p.full_name AS batter, t.latest_team AS team, p.batting_hand,
       b.balls, b.runs, COALESCE(o.outs, 0) AS outs,
       ROUND(b.runs * 100.0 / b.balls, 1) AS strike_rate,
       ROUND(b.runs * 1.0 / NULLIF(o.outs, 0), 1) AS average,
       ROUND(b.balls * 1.0 / NULLIF(o.outs, 0), 1) AS balls_per_out,
       ROUND(b.dots * 100.0 / b.balls, 1) AS dot_pct,
       ROUND(b.boundaries * 100.0 / b.balls, 1) AS boundary_pct,
       ROUND((SELECT lg_sr FROM lg), 1) AS league_sr,
       ROUND((SELECT lg_bpo FROM lg), 1) AS league_balls_per_out,
       CASE WHEN o.outs IS NULL OR b.balls * 1.0 / o.outs >= (SELECT lg_bpo FROM lg)
            THEN 1 ELSE 0 END AS gets_out_less
FROM bat b
JOIN players p ON p.player_id = b.player_id
LEFT JOIN outs o ON o.player_id = b.player_id
LEFT JOIN v_latest_team t ON t.player_id = b.player_id
WHERE b.balls >= :min_balls
ORDER BY strike_rate DESC, batter
"""
