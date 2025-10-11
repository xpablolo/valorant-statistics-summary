# valorant-statistics-summary
Creation of excel file of in-depth statistics from a list of teams and matches

TODO:
- Make a better interactive input for the selection of matches for the analysis
- Be able to select which stats/KPIs to include in teh xlsx
- etc

## Web visualization (JSON export + simple demo)

After generating an Excel (e.g., `files/test.xlsx`) with `main.py`, you can export the same rows to JSON and load them on a web page with filters.

- Export JSON: `python scripts/export_json.py files/test.xlsx files/test.json`
- Start local server: `python -m pip install flask` then `python web/app.py`
- Open: http://127.0.0.1:8000 (the page fetches `/data/dataset_players.json` and renders a filterable table)

Event and Date filters
- The demo includes Event and date range controls. Use the unified dataset builder below to generate rows with `Event` and `Date`.
- The legacy exporter (`scripts/export_json.py`) normalizes a `Date` column to ISO `yyyy-mm-dd` if present.

## Unified dataset for the website

To publish a comprehensive site covering all players and events, generate a unified dataset that mirrors the Excel KPIs (overall + per-agent) and adds `Event` and `Date` per row.

- Build dataset (EMEA teams, all predefined events):
  `python scripts/build_dataset.py files/dataset_players.json`

- Custom team/event selection:
  `python scripts/build_dataset.py files/dataset_players.json "TH,TL,G2" "emea_kickoff,emea_stage1"`

This writes `files/dataset_players.json` with rows of the form:
- Team, Name, Agent (Overall or specific agent)
- Maps, Rounds, ACS, Kills, Deaths, Assists, … (all KPIs from the Excel)
- Event (e.g., "EMEA Stage 1" or "All")
- Date (event start date in yyyy-mm-dd for filtering)

Then run the web server and open the demo:
`python web/app.py` → http://127.0.0.1:8000
