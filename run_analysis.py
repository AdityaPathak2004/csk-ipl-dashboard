# Re-runs every analysis behind the dashboard, without starting the dashboard.
#
#   python run_analysis.py
#
# For each question and each season choice (2024, 2025, 2026 and all three together) it saves the
# result table to results/ as CSV, and prints the same one-sentence finding the dashboard shows.
# It uses the dashboard's own SQL (queries.py) and rules (app.py), with the dashboard's default
# settings: the default minimum balls for each tab, and "only batters who get out less often than
# average" ticked.

import os
import time

import queries as q
import app as A

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "results")
SEASONS = ["2024", "2025", "2026", q.ALL_SEASONS]


def min_balls(key, season):
    all_seasons, one_season = A.MIN_DEFAULTS[key]
    return all_seasons if season == q.ALL_SEASONS else one_season


def save(df, name):
    df.to_csv(os.path.join(OUT, f"{name}.csv"), index=False)
    return df


def heading(text):
    print(f"\n{text}\n{'-' * len(text)}")


def main():
    start = time.time()
    os.makedirs(OUT, exist_ok=True)

    heading("Q1. In which phase does CSK fall furthest behind the rest of the league?")
    gaps = save(q.run(q.Q1_PHASE_GAPS), "q1_phase_gaps_by_season")
    save(q.run(q.Q1_OVER_GAPS), "q1_over_by_over_2024-26")
    for s in SEASONS:
        print(" ", A.q1_finding(gaps[gaps.season == s], s))

    heading("Q1b. Middle overs (7-15): is it pace or spin that slows CSK down, and who could fix it?")
    for s in SEASONS:
        t = save(q.run(q.Q1B_MIDDLE_BY_TYPE, season=s), f"q1b_middle_overs_pace_vs_spin_{s}")
        save(q.run(q.Q1B_CSK_VS_SPIN, season=s, min_balls=A.CSK_MIN_BALLS), f"q1b_csk_batters_vs_spin_{s}")
        best = q.run(q.Q5_BEST_VS_TYPE, bowl_type="spin", phase="Middle", season=s, min_balls=min_balls("q1b", s))
        best = save(best[best.gets_out_less == 1], f"q1b_best_batters_vs_spin_{s}")
        print(" ", A.q1b_summary(t, s) + A.top_target_sentence(best))

    heading("Q2. Who scores fastest at the death (overs 16-20) without getting out a lot?")
    for s in SEASONS:
        d = q.run(q.Q2_DEATH_BATTERS, season=s, min_balls=min_balls("q2", s))
        d = save(d[d.gets_out_less == 1], f"q2_death_finishers_{s}")
        print(" ", A.q2_finding(d, s))

    heading("Q3. Which powerplay (overs 1-6) bowlers keep it tight and still take wickets?")
    for s in SEASONS:
        d = save(q.run(q.Q3_POWERPLAY_BOWLERS, season=s, min_balls=min_balls("q3", s)), f"q3_powerplay_bowlers_{s}")
        print(" ", A.q3_finding(d, s))

    heading("Q4. How much does CSK lean on its top one or two players?")
    dep = save(q.run(q.Q4_DEPENDENCE), "q4_top_two_share_all_teams")
    for what in ("runs", "wickets"):
        print(" ", A.q4_finding(dep[dep.what == what], what))
    ww = save(A.with_without_table(), "q4_csk_with_and_without_key_players")
    judged = ww[ww.missed >= A.SMALL_SAMPLE]
    clear = judged[judged.verdict != "no clear difference"]
    print(f"  With/without: {len(judged)} key players missed at least {A.SMALL_SAMPLE} matches; "
          f"{len(clear)} show a clear difference in CSK's win % (95% Wilson intervals).")

    heading("Q5. How do CSK batters handle pace and spin at Chepauk?")
    ch = save(q.run(q.Q5_CHEPAUK), "q5_chepauk_csk_vs_visitors")
    vs = save(q.run(q.Q5_VENUE_SPIN), "q5_grounds_run_rate_and_spin")
    print(" ", A.q5_finding(ch, vs))
    for bt in ("spin", "pace"):
        for s in SEASONS:
            b = q.run(q.Q5_BEST_VS_TYPE, bowl_type=bt, season=s, min_balls=min_balls("q5", s))
            save(b[b.gets_out_less == 1], f"q5_best_batters_vs_{bt}_{s}")

    n = len([f for f in os.listdir(OUT) if f.endswith(".csv")])
    print(f"\nSaved {n} result tables to results/ in {time.time() - start:.1f} s.")


if __name__ == "__main__":
    main()
