# Where is CSK losing ground?

A ball-by-ball look at IPL 2024–2026 for the Chennai Super Kings auction: which phases CSK fall behind
the league in, and which players around the league could close the gap. Built with **Dash**, **SQLite**
and **Plotly** for EAS 503 at the University at Buffalo.

**Authors:** Aditya Pathak, Nikhil Nagardona and Naga Rakesh Chowdary Nallamothu

**Live dashboard:** https://adityapathak2004.github.io/csk-ipl-dashboard/

**Report (IEEE format):** [report/csk_ipl_report.pdf](report/csk_ipl_report.pdf)

![The dashboard's first tab: CSK's batting and bowling gaps by phase](docs/screenshot.png)

## What it answers

| Tab | Question |
|---|---|
| 1. Phase gaps | In which phase does CSK fall furthest behind the rest of the league? |
| 1b. Middle overs vs spin | Is it pace or spin that slows CSK down in overs 7–15, and who could fix it? |
| 2. Death finishers | Who scores fastest at the death without getting out a lot? |
| 3. Powerplay bowlers | Which new-ball bowlers keep it tight and still take wickets? |
| 4. Dependence on stars | How much does CSK lean on its top one or two players? |
| 5. Chepauk and spin | How do CSK batters handle pace and spin at their home ground? |

Every player tab has a season picker (2024, 2025, 2026 or all three) and a minimum-balls slider.

## Run it on your computer

You need Python 3.11 or newer. The database is included, so no API key or internet connection is needed.

```bash
python -m venv .venv
source .venv/bin/activate          # on Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt
python app.py
```

Then open http://127.0.0.1:8051/ in a browser. Press Ctrl+C in the terminal to stop it.

Two more scripts re-run the work without the dashboard:

```bash
python run_analysis.py   # re-runs every analysis, prints each finding, saves the tables to results/
python export_data.py    # writes data/schema.sql, data/csv/ and data/README.md from the database
```

`run_analysis.py` uses the same SQL and settings as the dashboard, so the findings it prints are the ones
the dashboard shows.

## How the GitHub Pages version works

GitHub Pages can only serve files, not run Python. So on every push, a GitHub Action
(`.github/workflows/pages.yml`) runs `static_site/build.py`, which uses the Dash app itself:

- the page is generated from `app.layout`, so the headings, notes and controls match the Dash app
- charts that only change with the season come straight out of `app.py`'s callbacks
- query results are saved to `data.json`, and `static_site/app.js` redraws the slider and filter
  charts and tables in the browser with the same rules as `app.py`

To build it yourself: `python static_site/build.py`, then open `_site/` with any static file server.

## The report

`report/csk_ipl_report.pdf` is the written report in IEEE conference format. Every number, table and
figure in it is produced by `report/make_report_assets.py`, which imports `queries.py` and `app.py`, so
the report and the dashboard always agree. To rebuild it (needs matplotlib and a LaTeX installation):

```bash
python -m pip install matplotlib
python report/make_report_assets.py
cd report && latexmk -pdf csk_ipl_report.tex
```

## Project structure

```
csk-ipl-dashboard/
├── app.py                  # Dash app: layout and callbacks
├── queries.py              # all the SQL, shared by the app, run_analysis.py and the report script
├── theme.py                # colours, fonts and the Plotly chart style
├── run_analysis.py         # re-runs every analysis and saves the result tables to results/
├── export_data.py          # exports the database to data/schema.sql, data/csv/ and data/README.md
├── requirements.txt        # Python packages
├── assets/
│   ├── style.css           # page styling (Dash loads it automatically)
│   └── fonts/              # IBM Plex Sans + Source Serif 4 (SIL Open Font License)
├── data/
│   ├── ipl.db              # SQLite database: matches, innings, every delivery, players, venues
│   ├── schema.sql          # its tables, indexes and views
│   ├── csv/                # every table as a CSV file
│   └── README.md           # data dictionary: what each table and column means
├── static_site/
│   ├── build.py            # builds the GitHub Pages version into _site/
│   └── app.js              # the Pages version's controls, charts and tables
├── report/
│   ├── csk_ipl_report.pdf  # the IEEE-format report
│   ├── csk_ipl_report.tex  # its LaTeX source (IEEEtran class included)
│   ├── make_report_assets.py   # writes generated/ (numbers, tables) and figures/
│   ├── generated/
│   └── figures/
├── docs/screenshot.png
└── .github/workflows/pages.yml
```

## Data and definitions

- Ball-by-ball data from [Cricsheet](https://cricsheet.org); matches, squads and player styles from CricketData.org.
- `data/ipl.db` holds 223 fixtures, 435 innings, 51,901 deliveries, 312 players and 14 venues. Every table
  is also in `data/csv/`, and `data/README.md` explains each column.
- Phases: powerplay is overs 1–6, middle overs 7–15, death overs 16–20.
- "Rest of the league" adds together every ball the other 9 teams faced or bowled.
- Outs count every dismissal except retired hurt, against the player who was out (run-outs included).
- Team is the last team a player played for in 2024–26.

## Changes (December 2026)

Fixes
- Blank chart on page load: Dash builds all the charts at the same time and Plotly Express is not
  thread-safe, so the death-overs chart sometimes failed (error 500). Figure-building callbacks now
  take turns (`one_at_a_time` in app.py).
- One definition of "outs" everywhere (`BATTER_OUT` in queries.py). Tab 5 used to leave out run-outs
  while Tab 2 counted them.
- Tab 5's "gets out less often than average" filter no longer drops batters who were never dismissed.
- Tab 1's note now says what the SQL does (all other teams' balls added together, not an average of
  9 team rates).
- Database: added missing bowling styles for Brijesh Sharma (right-arm medium), Yash Raj Punja and
  Raghu Sharma (both right-arm legbreak). Their balls used to drop out of every pace/spin split.

New
- Tab 1b, middle overs vs spin.
- Season picker on tabs 1b, 2, 3 and 5; picking one season lowers the minimum-balls slider to a
  sensible default.
- Win % with/without table: 95% likely ranges, a verdict column, and grey rows for small samples.
- Redesign: report-style layout in the CSK colours (navy header, signature yellow for CSK's own
  numbers, orange where CSK trail the league, cerulean where they lead), a summary of the findings
  at the top (worked out from the data), bundled fonts, colour pairs checked for colour blindness,
  and the ground chart redrawn as dots so the axis doesn't have to start at zero.
- Header picture: CSK's batting gap in each of the 20 overs (orange below the line where CSK
  scored slower than the league, cerulean above where faster), with the phase totals under it.
- Tab bar stays at the top while scrolling, matching navy footer, favicon, and a preview image
  when the link is shared.
- A one-line takeaway at the top of every tab, worked out from the current season, slider and
  filter settings.
- Scatter charts place player names so they don't overlap (a name with no free spot moves to the
  hover box; CSK names always stay), and chart titles and legends share one row.
- Numbered tab badges, key numbers in bold in the summary, a two-column footer with a link to this
  repository, and a short grow-in for the header strip (skipped if the device asks for less motion).
- GitHub Pages version.

`q.run()` fills in `season="2024-26"` and `phase="All"` when they are not passed, so older code that
calls these queries still gets the same 2024–26 results.
