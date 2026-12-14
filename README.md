# Where is CSK losing ground?

A ball-by-ball look at IPL 2024–2026 for the Chennai Super Kings auction: in which phases of an innings
CSK fall behind the rest of the league, and which kinds of player would close the gap. Final project for
EAS 503 at the University at Buffalo, built with **Python, sqlite3, pandas and Dash**.

**Authors:** Aditya Pathak, Nikhil Nagardona and Naga Rakesh Chowdary Nallamothu

- **Live dashboard:** https://adityapathak2004.github.io/csk-ipl-dashboard/
- **Report (IEEE format, with a technical appendix):** [report/csk_ipl_report.pdf](report/csk_ipl_report.pdf)
- **Article for Medium:** [article/medium_article.md](article/medium_article.md)

![The dashboard's opening view](docs/screenshot.png)

## The stakeholder and the questions

The stakeholder is **CSK's auction and strategy team**, and the decision is which players to buy. CSK won 17
of 42 completed matches in 2024–2026. Each question leads to a buying decision:

| # | Question | What we found | Decision |
|---|---|---|---|
| Q1 | In which phase does CSK fall furthest behind, and is it pace or spin? | Batting is behind in every phase, most in overs 7–15 (−0.77 runs an over), almost all of it against spin (124.3 vs 142.3 runs per 100 balls). Bowling is ahead in every phase. | Buy a middle-order batter who attacks spin |
| Q2 | Who finishes an innings fast without getting out often? | The ten fastest death-over batters all play elsewhere; CSK's best ranks 13th of 40. | Sign a proven finisher |
| Q3 | Which powerplay bowlers are cheap, hard to score off and take wickets? | CSK's Khaleel Ahmed ranks 8th of 41; CSK concede 0.34 runs an over fewer than the league. | Keep the new-ball attack |
| Q4 | How much does CSK rely on its top two players? | Two bowlers took a bigger share of CSK's wickets than other teams' top two in 8 of 9 season-phases. No single player changed results. | Add a third wicket-taker |
| Q5 | Does Chepauk favor spin, and do CSK bat better there? | Slowest ground in the league (8.80 runs an over); CSK bat slightly slower than visitors against spin there. | Pick batters for spin first |

## How the project meets the brief

| Requirement | Where |
|---|---|
| Python 3.9+ and sqlite3 only | SQL (standard-library `sqlite3`) manages the data: normalization, joins and every answer. Python parses the raw files and runs the Dash app. Tested on Python 3.9 and 3.13. |
| Mine a non-normalized dataset | `data/raw/ipl_json.zip`: Cricsheet's nested JSON, one file per match (plus the CricketData.org extracts) |
| Normalize to 3NF, documented in a technical appendix | `build_database.py` (raw → 1NF in Python), `data/schema.sql` + `data/normalize.sql` (1NF → 3NF in SQL); Appendices A–C of the report |
| Stakeholder and five action-oriented questions | Report sections I and III; the table above |
| Answer with SQLite queries, at least two with joins | `queries.py`: 11 queries, 8 with explicit joins (up to 6), all reading the 7-join view `v_balls` |
| Corroborate with pandas using merge/join, and report differences | `pandas_normalize.py` rebuilds all 12 tables (12 of 12 identical); `pandas_analysis.py` redoes every answer (34 of 34 identical) and writes `results/sql_vs_pandas_differences.md` |
| Five Python visualizations | `make_figures.py` → `figures/` (matplotlib) |
| Dash app for a public audience | `app.py` (and the static copy on GitHub Pages) |
| Presentation | `presentation/` (PowerPoint and PDF, with speaker notes) |
| Journalistic piece | `article/` |

## Run it on your computer

You need Python 3.9 or newer. The database is included, so nothing has to be downloaded.

```bash
python -m venv .venv
source .venv/bin/activate          # on Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt

python build_database.py    # raw files -> 1NF CSVs (Python) -> 3NF data/ipl.db (SQL), about 3 seconds
python run_analysis.py      # every SQL answer, printed and saved to results/
python pandas_analysis.py   # all of it again in pandas: tables and answers compared, differences reported
python make_figures.py      # the five visualizations, in figures/
python app.py               # the dashboard, at http://127.0.0.1:8051/  (Ctrl+C to stop)
```

`build_database.py` is optional, because `data/ipl.db` is already built; running it rebuilds the database
from `data/raw/` and checks it (foreign keys, integrity, and that every run in the raw files is in the
database). `python export_data.py` writes every table to `data/csv/` and the data dictionary
`data/README.md`.

## From raw data to 3NF

1. **Raw (not normalized).** `data/raw/ipl_json.zip` is Cricsheet's IPL archive, one nested JSON file per
   match: innings contain overs, overs contain deliveries, and player names repeat on every ball.
   `cricketdata_fixtures.csv` (223 fixtures) and `cricketdata_players.csv` (312 player profiles) come from
   CricketData.org, and `manual_fixes.csv` adds three missing bowling styles.
2. **1NF.** `build_database.py` flattens each match to one row per ball (`data/interim/deliveries_1nf.csv`,
   51,901 rows, 30 columns) and one row per player in each playing XI.
3. **2NF and 3NF, in SQL.** The 1NF files are loaded into staging tables. SQL queries first check that each
   dependency holds in the flat data (9 checks), then `data/schema.sql` creates the 12 tables (keys, foreign
   keys, `CHECK` constraints, indexes, two views) and `data/normalize.sql` fills them with `INSERT ... SELECT`
   and joins: match facts move to `matches`, innings facts to `innings`, and every transitive dependency gets
   its own table (`venues`, `players`, `bowling_styles`, `teams`, `seasons`, `phases`). Extras and wickets
   get their own tables, because one ball can carry two kinds of extra.
4. **Same again in pandas.** `pandas_normalize.py` builds the 12 tables from the same 1NF files with
   `merge`, `concat`, `drop_duplicates` and `melt`, and every table matches the database.

The report's Technical Appendix lists the functional dependencies of every table.

## Project structure

```
csk-ipl-dashboard/
├── build_database.py       # raw JSON + CSV -> 1NF files (Python) -> 3NF SQLite database (SQL), with checks
├── queries.py              # all the SQL that answers the questions, shared by everything below
├── run_analysis.py         # runs every query, prints each finding, saves results/
├── pandas_normalize.py     # builds the 12 tables again with pandas and compares them with the database
├── pandas_analysis.py      # answers every question again with pandas, compares, reports the differences
├── make_figures.py         # the five visualizations (matplotlib) -> figures/
├── app.py                  # Dash app: layout and callbacks
├── theme.py                # colours, fonts and the Plotly chart style
├── export_data.py          # writes data/csv/ and data/README.md from the database
├── requirements.txt
├── data/
│   ├── raw/                # the non-normalized source files
│   ├── interim/            # 1NF CSV files written by build_database.py
│   ├── schema.sql          # the 3NF tables, indexes and views
│   ├── normalize.sql       # the SQL that fills them from the 1NF staging tables
│   ├── ipl.db              # the SQLite database
│   ├── csv/                # every table as a CSV file
│   └── README.md           # data dictionary
├── figures/                # the five visualizations, PNG and PDF
├── results/                # written by run_analysis.py and pandas_analysis.py, including
│                           #   sql_vs_pandas_differences.md (what differed and how it was handled)
├── report/                 # IEEE report: PDF, LaTeX source, make_report_assets.py
├── article/                # the Medium article: Markdown, a self-contained HTML copy, PDF
├── presentation/           # the slides: PowerPoint and PDF
├── assets/                 # dashboard CSS and fonts (SIL Open Font License)
├── static_site/build.py    # builds the GitHub Pages copy of the dashboard
├── docs/screenshot.png
└── .github/workflows/pages.yml
```

## SQL and pandas: what differed

`python pandas_analysis.py` checks every table and answer against SQL and writes
`results/sql_vs_pandas_differences.md`. All 12 tables and all 34 answer tables are identical, but only after
handling these differences, which the script measures by switching pandas back to its own defaults:

| Difference | Effect if not handled | Handled by |
|---|---|---|
| SQLite's `ROUND()` sends exact halves away from zero; pandas sends them to the even digit | 105 values in 21 of 34 answer tables (e.g. 1.63 in SQL, 1.62 in pandas) | rounding with `decimal.ROUND_HALF_UP`, as SQLite does |
| `RANK()` gives ties the lowest shared rank; `rank()` averages them | 173 values in 3 of 4 powerplay tables | `rank(method="min")` |
| SQL joins a fixture to its scorecard with the teams in either order (`OR`); `merge()` needs equal keys | only 118 of 219 scorecards linked | a key of the date and both teams in alphabetical order |
| Neither keeps tied rows in a set order | rows out of line | a name tie-break in every `ORDER BY` and a stable sort in pandas |
| `NULL` keeps integer columns integer; `NaN` makes them floats; `read_csv()` guesses types | IDs and match numbers become 12.0 | read as text, nullable `Int64` |

## The public site

GitHub Pages serves files and cannot run Python, so on every push a GitHub Action runs
`static_site/build.py`. That script, also in Python, renders the Dash layout, runs every dashboard callback
for every choice a reader can make (season, bowling type, runs or wickets) and writes the results as one
static page: the charts are Plotly's own HTML and the controls switch between the pre-built versions with
CSS. The workflow uses Python 3.12, because GitHub's runners no longer offer 3.9; the code itself runs on
3.9.

## The report and the article

`report/csk_ipl_report.pdf` is written for the stakeholder, with a separate Technical Appendix (data
mining, normalization, schema, SQL, pandas corroboration, reproducibility). Every number, table and figure
in it comes from `report/make_report_assets.py`. To rebuild it you need a LaTeX installation:

```bash
python report/make_report_assets.py
cd report && latexmk -pdf csk_ipl_report.tex
```

`article/medium_article.md` is the journalistic piece; `python article/build_article.py` turns it into
`article/medium_article.html`, a self-contained page that can be pasted into Medium's editor.

## Data and definitions

- Ball-by-ball data from [Cricsheet](https://cricsheet.org); fixtures and player profiles from
  [CricketData.org](https://cricketdata.org). 219 of the 223 fixtures have ball-by-ball data; the other four
  were abandoned with no result.
- Phases: powerplay is overs 1–6, middle overs 7–15, death overs 16–20.
- "The league" or "the rest of the league" adds together every ball the other 9 teams faced or bowled.
- A dismissal counts against the player who was out (run-outs included) and every kind counts except
  retired hurt.
- A player's team is the last team he played for in 2024–26.
- "Gets out less often than average" keeps batters whose balls per dismissal is at least the league average
  for the same overs and bowling type; batters who were never dismissed pass.
- Win % with and without a player comes with a 95% Wilson interval. A difference counts as clear only when
  the two intervals don't overlap; players who missed fewer than 5 matches are greyed out.
- The CricketData.org files were exported from the project's earlier database, which had been loaded from the
  API (the API needs a personal key, so the saved files are the reproducible source).
