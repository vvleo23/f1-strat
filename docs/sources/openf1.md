<!--
AI assistance: OpenAI GPT-5.6 Sol and GPT-6.1 Sol 
Scope: Drafting and structuring source and interface documentation; English domain terminology.
-->
# OpenF1

**Status:** Season-parameterized discovery, Core session ingestion, replay/full extensions, results, standings, automatic local geometry, and bounded post-session scheduling are implemented.

[OpenF1](https://openf1.org/) is the primary event-oriented source. Its HTTP API provides structured historical Formula 1 data with absolute timestamps and stable session keys.

## Use in this project

| Endpoint | Main data | Use |
|---|---|---|
| `meetings`, `sessions` | keys, names, session types, start and end times | Event selection, session discovery, master data, and replay boundaries |
| `drivers` | number, acronym, team, colour | Driver and team dimensions |
| `laps`, `intervals`, `position` | lap timing, gaps, positions | Point-in-time race state |
| `pit`, `stints` | stops, compounds, tyre age | Observed strategy |
| `starting_grid` | official race grid and qualifying lap duration, queried with the Qualifying session key | Grid-to-finish comparison, joined to Race by meeting |
| `weather` | timestamped measurements | Session-weather observations |
| `race_control` | flags, categories, messages | Replay and track status |
| `team_radio` | selected audio URLs, timestamps, driver numbers | Optional Re-Live highlights |
| `location` | timestamped `x`, `y`, `z` | Vehicle movement and local centerline |
| `session_result`, `championship_drivers`, `championship_teams` | results, points, gaps, rank | Session results, latest standings, wins, and podium summaries |

OpenF1 is the primary source for meeting/session discovery and the replay timeline. One shared transport and Bronze path convention serve master data, weekend ingestion, replay, and verification. The pipeline discovers every advertised session, including sprint formats, before selecting sessions by purpose and `decision_time` and then selecting endpoints by session type. FastF1 overlap is retained only as a separate cross-check.

The `weekend` Core profile loads drivers, laps, stints, weather, and results where applicable. Practice attempts the published classification as an optional endpoint. Qualifying also attempts the official race grid. Sprint and Race also attempt championship standings. `replay` adds high-volume `location` and requests position, intervals, pits, and Race Control. Recorded positions are optional for practice and qualifying. The `weekend_complete_v1` profile adds replay data for Sprint and Race. With usable lap and location snapshots in one session manifest, the orchestrator checks their hashes and builds a local centerline.

OpenF1 `circuit_key` is the stable join to a reviewed or uniquely auto-verified Wikidata identity. OpenF1 provides the source identity but not the WGS84 weather-reference coordinate.

## Access

- Base URL: `https://api.openf1.org/v1`
- Historical HTTP GET requests without authentication outside OpenF1's live window
- OpenF1 classifies the interval from 30 minutes before a session until 30 minutes after it as live. During an observed live window on 11 September 2026, the service also rejected an unauthenticated request for historical session `11342` and stated that global API access, including past sessions, was restricted to authenticated users until the live session ended.
- Bounded timeouts, retries with backoff, and at most 30 community requests per minute
- Immutable content-addressed Raw Parquet snapshots plus compatible latest paths under `data/raw/`

Historical jobs therefore avoid relying on anonymous access during live windows. The local scheduler attempts Core ingestion at `T+1 h` and retries incomplete sessions at `T+5 h`. Existing valid endpoint snapshots are reused during the retry. The GitHub Actions workflow refreshes the calendar twice a week and uses its saved schedule to start results and replay jobs from `T+1 h`, with bounded retries.

Team radio is sparse. The endpoint supplies recording timestamps and audio URLs. We record when each MP3 was actually retrieved. Re-Live uses that observed availability and offers later clips in the post-session archive. Individual audio downloads use a fixed source host, bounded time and size, and per-clip manifest status. The hosted archive requires separate approval before export.

Both local offsets are relative to the planned session end, so the second attempt is four hours after the first. The one-hour buffer exceeds the documented 30-minute post-session live window, but delayed sessions or another live session can still block requests. Local watch mode refreshes the calendar at each known wake-up and records fallback to a saved calendar if refresh fails.

Lap ingestion checks internal lap-number gaps per driver. Missing numbers are retained as `coverage.missing_laps` in the endpoint manifest and mark the session `partial`. Gapped caches are refetched on a later ingestion attempt; a partial response is preserved as an immutable snapshot without replacing a complete latest cache. This is not a complete driver or race-distance coverage check. Lap numbers must be positive integers and are capped at 1,000 as a defensive validation limit for this application's session scope.

## Verification

`f1_pipeline.sources.weekend_weather_pipeline` discovers and ingests Practice 1 (`11335`), Practice 2 (`11336`), Practice 3 (`11337`), Qualifying (`11338`), and Race (`11342`) instead of deriving sequential keys. Each applicable endpoint is checked independently for response shape, required fields, session identity, UTC timestamps, duplicate business keys, and Parquet read-after-write integrity.

The result records endpoint status, row count, raw and Silver paths, hashes, retrieval time, and error details in immutable session and weekend manifests. A failed endpoint does not remove successful snapshots or stop independent sessions, geometry, or weather jobs. Existing valid snapshots are reported as `stale` when reused. Geometry is persisted under `data/curated/dimensions/season=<year>/circuit_geometry.parquet` with a separate lineage manifest containing all input paths and hashes. Silver outputs cover session entries, laps, intervals, positions, pit stops, stints, Race Control events, weather observations, starting grids, session results, driver standings, team standings, and local centerlines.

## Limits

- Endpoint coverage and fields can vary by session.
- Anonymous historical access can be temporarily unavailable during an F1 live window even when the requested session is in the past.
- Free historical availability after a session is not a guaranteed publication schedule; jobs retry later without polling indefinitely.
- A complete historical table on disk is not automatically valid prediction input. Replay consumers receive only records released up to `decision_time`.
- `race_control.message` is semi-structured evidence, not an official steward-decision feed.
- OpenF1 weather is an observation source, not a substitute for an Open-Meteo forecast snapshot.
- `location.x/y/z` is approximate and has no documented geographic coordinate system.
- Location data may support relative movement and a local display centerline but cannot be placed on a world map without a validated transformation.
- Geometry resolution prefers the exact session, then its meeting, then the latest matching circuit in the selected season; 2026 additionally supports the former global table as a compatibility fallback.
- Original values, request parameters, session keys, retrieval time, and transformation metadata must remain traceable.
