# f1-strat

A Python data pipeline for Formula 1 race-weekend data, with a dashboard for loading, inspecting, and replaying sessions.

## Project structure

- [Source adapters and weekend ingestion](src/f1_pipeline/sources/) load OpenF1 session data, resolve circuit coordinates through Wikidata, and capture Open-Meteo forecasts. FastF1 supports a separate cross-check.
- The pipeline keeps immutable Bronze snapshots under `data/raw/` and validated Silver facts, season dimensions, and manifests under `data/curated/`. Manifests record source, status, retrieval time, and snapshot references. Calculation outputs are stored under `data/artifacts/`.
- The [local scheduler](src/f1_pipeline/scheduler.py) and [job service](src/f1_pipeline/job_service.py) run ingestion jobs. The [Dashboard workflow](.github/workflows/dashboard.yml) runs scheduled ingestion and packages the public export. The [React dashboard](web/) reads the curated views and exports.

## Dashboard

The React dashboard uses manifest-backed views in two builds. The public dashboard provides the calendar, session results, standings, driver and teammate comparisons, pit stops, F1.5, weekend weather, recorded timing, Re-Live, team radio when approved, qualifying predictions, and pipeline activity. The weekend page shows session start times, the selected session's classification, and the qualifying prediction. Race strategy and interactive job controls are part of the local application.

The schedule uses a rotatable globe with country boundaries, a horizontal round selector, and a session panel. Use the wheel, pinch gesture, or zoom buttons to change scale. Session times default to the device time zone. The header switches calendar and analysis times to UTC. Circuit markers use verified Wikidata coordinates. The bundled Natural Earth base map is included via [world-atlas](https://github.com/topojson/world-atlas). Model-grid elevation describes the [Open-Meteo](https://open-meteo.com/) forecast cell. The 2026 Bahrain Grand Prix uses Malaysia as the host country for the Sepang coordinates and forecast. [Formula 1 host announcement](https://corp.formula1.com/formula-1-and-fia-confirm-that-malaysia-will-join-the-2026-calendar-as-host-venue-for-the-bahrain-grand-prix/)

Driver and constructor standings each show possible final positions when the scoring calendar and a verified standings snapshot are available.

Recorded replay aligns OpenF1 location, position, lap-start, and gap samples backward against the playback clock. The archive uses source event timestamps for recorded timing. Supplemental observations require both event and availability timestamps at or before the playback time. The track is drawn from already revealed location samples. For programmatic playback, the local replay endpoint accepts an optional UTC `decision_time` to trim the response server-side.

The local Replay page defaults to the existing Re-Live renderer with Circle of Doom, stored track geometry, position and tyre history, race control, observed weather, and the now, +10, +30 and +60 minute forecasts. Re-Live uses historical reconstruction for the track display. The Recorded timing tab provides the backward-aligned recording. Select a focus driver to load their saved race strategy or submit a calculation. Team radio has playback controls in Re-Live and a separate post-session archive with locally available audio and transcripts.

### GitHub Pages

1. Run **Dashboard → update** with `publish` off to validate the export. An explicit season retries incomplete jobs for that season. Use `backfill` with `2026` to validate the full 2026 results archive or `reuse` with the run ID of its approved export.
2. Set **Settings → Pages → Source** to **GitHub Actions**. After confirming redistribution, open **Settings → Secrets and variables → Actions → Variables** and add the repository variable `PUBLISH_SEASON_DATA` with value `true`. For audio and transcripts, add `PUBLISH_TEAM_RADIO=true` after confirming their redistribution separately.
3. Run `update` on `main` with `publish` enabled. If a previous deployment exists and the workflow reports a missing checkpoint, recover an approved artifact or use `bootstrap` to explicitly start a new archive. Open the dashboard URL from the successful **Deploy public dashboard** step. The run summary reports package size, session coverage, and job status.

The workflow refreshes the OpenF1 calendar on Mondays and Thursdays at 03:13 UTC. At minutes 07, 22, 37, and 52 it checks a small saved job clock without contacting OpenF1. Forecast, prediction and completed-session jobs use the saved calendar and start when due. A manual update can refresh the calendar early. The workflow also revisits the previous season for incomplete work. Scheduled runs can be delayed, and GitHub disables them after 60 days without repository activity in a public repository. [GitHub schedule behavior](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)

Approved season exports, the saved calendar, and the next job time are stored as Actions artifacts. The scheduled calendar runs also renew the season export checkpoint when there are no new results. Incremental runs add new sessions in batches. If a newer verified backfill is available, the next update incorporates its results while preserving the previous export's other seasons and replay files.

Pages defaults to the latest prior season with data until Monday at 00:00 UTC in the week of the first scheduled session of the new season. Cancelled and postponed sessions do not affect the switch. The new calendar can be opened from the season selector as soon as it is available. The switch is calculated from the calendar each year.

The public job priority is observed Open-Meteo forecasts and Qualifying or Sprint Qualifying predictions before the target session, then completed-session classification, replay, and approved team radio. A qualifying prediction uses data acquired before the start, keeps each saved calculation version, and compares the latest pre-start prediction with the later classification. Short practice-to-qualifying gaps may leave the prediction unavailable. Replay and Re-Live are loaded per session from compressed assets. Team radio exposes approved recordings and available transcripts. The static export keeps previous valid results and replay when an upstream response is incomplete.

Use `demo` for the bundled Hungaroring demo or enable `include_replay` for the Sepang showcase with recorded timing, Re-Live and historical qualifying prediction. The demo also provides the prebuilt `f1-strat-local` artifact.

For a local preview, run `npm --prefix web run build:pages` and set `PYTHONPATH=src`. Run `python -m f1_pipeline.dashboard.web_server --export web/pages-dist/data` for the bundled demo. Add `--include-replay` for the Sepang showcase and `--fetch-showcase` when its data needs downloading first. For a verified season snapshot, run `python -m f1_pipeline.dashboard.season_archive --season 2026 --export web/pages-dist/data`. Add `--backfill` to fetch the season first. Serve `web/pages-dist` with a static HTTP server.

## Project goal

Provide an automated pipeline that makes Formula 1 session data and weather forecasts available together with clear origin and consistent timestamps. This provides a reproducible foundation for race-weekend analyses, historical replay, and comparisons between forecasts and observed weather.
Sources used:
- **OpenF1:** session metadata, laps, results, race events, and observed track weather.
- **FastF1:** independent checks of lap counts and lap times. Observed weather is stored when available.
- **Open-Meteo:** weather forecasts for the circuit and session times.
- **Wikidata:** circuit identity and geographic coordinates for weather requests.

## Verification

With the Python environment active and `PYTHONPATH=src`, run `python -m unittest discover -s tests/unit`. From the project root, run `npm --prefix web run build` and `npm --prefix web run build:pages` to check both frontend builds. The static export validator runs with `python -m f1_pipeline.dashboard.season_update --verify --export web/pages-dist/data` after a season update.

- Race results, standings, wins, podiums, and teammate comparisons.
- **Driver stats → Qualifying to finish** shows season totals and race details for Grand Prix positions and points gained or lost. Position change is qualifying rank minus classified race rank. Points change is recorded race points minus a hypothetical qualifying baseline of 25, 18, 15, 12, 10, 8, 6, 4, 2, and 1 for P1 through P10, and zero from P11. Each metric sums only comparable rounds.
- F1.5 Grand Prix and Sprint results with custom team and driver exclusions.
- Teammate comparisons with overall, Dry, and Wet values and qualifying/race head-to-head. Sprint and Sprint Qualifying count as race and qualifying. Wet requires observed rain, a recorded intermediate/wet stint, or an explicit wet-weather race-control message.
- Lap pace and tyre-stint analysis, including OpenF1/FastF1 comparisons.
- Forecast versus observed track weather.
- Track geometry and historical replay with a shared decision-time boundary.
- Qualifying baseline comparisons and exploratory pit-loss/strategy evaluations.

These analyses verify the data flow and expose limitations. Broader model validation remains open.

## Scheduling and reliability

To use the local scheduler, run `python -m f1_pipeline.scheduler --season 2026 --watch` in a separate terminal. It waits for known event times and refreshes the calendar at startup and each wake-up. A failed refresh records its error and falls back to the existing local calendar when available. Changes that move an event before the next known wake-up require a scheduler restart.

| Trigger | Action |
|---|---|
| Session start −24 h, −6 h, −1 h | Attempt a separate forecast capture. |
| Planned session end +1 h | Attempt Core ingestion for that session. |
| Planned session end +5 h | Retry only after an incomplete or failed first attempt. |

The retry is five hours after session end, four hours after the first scheduled attempt. The one-hour delay provides a buffer beyond OpenF1's live window, which ends 30 minutes after a session. Delays, outdated calendar data, or another live session can still prevent access. The local scheduler automatically loads Core data. The hosted workflow also queues replay as described above. [OpenF1 access](https://openf1.org/#access)

## AI assistance

All team members used AI assistance (OpenAI GPT, Anthropic Claude) throughout implementation and documentation. The table and file headers list the main areas, not every assisted line.

| Area | Files | Disclosed assistance |
|---|---|---|
| API, source, and interface documentation | [Source cards](docs/sources/) | Drafting and structuring source roles, access, interface contracts, and limitations. Original provider references remain the factual sources. |
| Tests | [API client tests](tests/unit/test_openf1_client.py), [ingestion tests](tests/unit/test_openf1_weekend.py), [weather pipeline tests](tests/unit/test_weekend_weather_pipeline.py) | Drafting selected tests from API documentation and project rules using controlled responses. Checks cover response handling, validation, missing data, source failure isolation, and temporal boundaries. These tests verify our code, not live provider availability. |
| Master data | [master_data.py](src/f1_pipeline/master_data.py) | Implementing season dimensions, identity handling, and data preparation from OpenF1. |
| Circuit layout | [geometry.py](src/f1_pipeline/geometry.py) | Developing local centerline reconstruction from OpenF1 vehicle-location coordinates. |
| Wikidata coordinates | [wikidata.py](src/f1_pipeline/sources/wikidata.py), [weekend_weather_pipeline.py](src/f1_pipeline/sources/weekend_weather_pipeline.py) | Circuit candidate search, identity and coordinate validation, and pipeline integration. Coordinates remain sourced from Wikidata evidence. |
| English domain terminology and ubiquitous language | [master_data.py](src/f1_pipeline/master_data.py), [session_facts.py](src/f1_pipeline/session_facts.py), and source cards | Naming domain entities, facts, fields, and documentation terms. |
| README | [README.md](README.md) | English wording, translation, structure, and documentation updates. |
| Source error handling and concurrent jobs | [openf1.py](src/f1_pipeline/sources/openf1.py), [openf1_weekend.py](src/f1_pipeline/sources/openf1_weekend.py), [weekend_weather_pipeline.py](src/f1_pipeline/sources/weekend_weather_pipeline.py), [persistence.py](src/f1_pipeline/persistence.py) | Source error/empty-response handling and shared-write protection for concurrent weekend jobs. |
| Admin panel, replay, and dashboard fixes | [admin_panel.py](src/f1_pipeline/dashboard/admin_panel.py), [job_runner.py](src/f1_pipeline/job_runner.py), [circle_of_doom.py](src/f1_pipeline/replay/circle_of_doom.py), [race_strategy.py](src/f1_pipeline/analysis/race_strategy.py), [app.py](src/f1_pipeline/dashboard/app.py), [re_live_component.py](src/f1_pipeline/dashboard/re_live_component.py), [read_models.py](src/f1_pipeline/dashboard/read_models.py) | Pipeline-activity panel with live job progress, retirement rule and open-lap projection in the replay, race-status message handling, long-run tyre profile, forecast/wind display, and Sprint Qualifying in the teammate comparison. |

## Setup and start

Install Python 3.14 and download or clone this repository.

### Step 1: Install dependencies

`requirements.txt` pins the directly used packages to the versions tested with Python 3.14. Pip resolves transitive dependencies, including Matplotlib through FastF1.

Windows PowerShell:

```powershell
cd C:\path\to\f1-strat
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

macOS Terminal:

```bash
cd /path/to/f1-strat
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

### Step 2: Start the job service

Keep this terminal running.

Windows PowerShell:

```powershell
cd C:\path\to\f1-strat
.\.venv\Scripts\Activate.ps1
$env:PYTHONPATH = "src"
python -m f1_pipeline.job_service
```

macOS Terminal:

```bash
cd /path/to/f1-strat
source .venv/bin/activate
export PYTHONPATH="src"
python -m f1_pipeline.job_service
```

### Step 3: Start the dashboard in a second terminal

On a source checkout, install Node.js 24 and run the following from the project root. With the workflow artifact, the dashboard is already built.

```text
npm --prefix web ci
npm --prefix web run build
```

Windows PowerShell:

```powershell
cd C:\path\to\f1-strat
.\.venv\Scripts\Activate.ps1
$env:PYTHONPATH = "src"
python -m f1_pipeline.dashboard.web_server
```

macOS Terminal:

```bash
cd /path/to/f1-strat
source .venv/bin/activate
export PYTHONPATH="src"
python -m f1_pipeline.dashboard.web_server
```

If PowerShell blocks activation, use `.\.venv\Scripts\python.exe` instead of `python` in each command.

### Step 4: Open and load data

Open [localhost:8502](http://localhost:8502). A fresh checkout starts with the bundled Hungaroring demo. Select a weekend or session and use its download action. The complete-weekend button loads all completed sessions plus Sprint/Race replay data. Use the refresh button to reread snapshots created by a separate scheduler run.

The previous Streamlit dashboard is available locally with `python -m streamlit run src/f1_pipeline/dashboard/app.py`.

For optional automatic loading, run `python -m f1_pipeline.scheduler --season 2026 --watch` in a third terminal with the same environment. See [scheduling and reliability](#scheduling-and-reliability) for timing, retries, and restart limits.
