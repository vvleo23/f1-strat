from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import pandas as pd

from f1_pipeline.dashboard.pit_loss import PitLossConfigError, load_pit_loss
from f1_pipeline.dashboard.read_models import (
    DashboardDataError, load_forecast, load_race_strategy, load_season_catalog,
    select_session_manifest,
)
from f1_pipeline.dashboard.re_live_component import CSS, HTML, JS
from f1_pipeline.dashboard.replay_details import (
    cut, pit_records, race_control_records, replay_weather_forecasts, strategy_evaluations,
    strategy_records, timestamp, weather_records,
)
from f1_pipeline.dashboard.replay_service import (
    REPLAY_REQUIRED_ENDPOINTS, build_replay_view, replay_decision_time, stint_history_payload,
)
from f1_pipeline.dashboard.team_radio import replay_radio
from f1_pipeline.dashboard.web_data import session_table
from f1_pipeline.dashboard.web_replay import visible_events
from f1_pipeline.sources.wikidata import meeting_host


@lru_cache(maxsize=3)
def reconstructed_view(season, meeting, circuit, key, focus, cutoff, pit_loss, manifest, revision, require_positions=True):
    return build_replay_view(
        key, season=season, meeting_key=meeting, circuit_id=circuit, focus_driver=focus,
        decision_time=cutoff, frame_seconds=4,
        pit_loss_seconds=pit_loss.seconds if pit_loss else None,
        vsc_pit_loss_seconds=pit_loss.vsc_seconds if pit_loss else None,
        sc_pit_loss_seconds=pit_loss.sc_seconds if pit_loss else None,
        require_positions=require_positions,
    ).payload


def re_live_payload(
    season: int, meeting_key: int, key: int, focus: int | None, *, calculation_dir: Path | None = None,
    public: bool = False, include_radio: bool = True,
) -> dict:
    catalog = load_season_catalog(season)
    selected = catalog.sessions.loc[
        catalog.sessions["session_id"].eq(f"openf1:session:{key}")
        & catalog.sessions["meeting_id"].eq(f"openf1:meeting:{meeting_key}")
    ]
    if selected.empty:
        raise DashboardDataError("The session is unavailable for this weekend.")
    session = selected.iloc[0]
    meeting = catalog.meetings.set_index("meeting_id").loc[session["meeting_id"]]
    circuit = catalog.circuits.set_index("circuit_id").loc[meeting["circuit_id"]]
    country = catalog.countries.set_index("country_id").loc[meeting["country_id"], "country_name"]
    host = meeting_host(meeting_key, circuit["source_circuit_key"])
    meeting_name = meeting["meeting_name"]
    if host:
        country = host[0]
        meeting_name = "Bahrain Grand Prix in Malaysia"
    roster = session_table(key, "drivers", None)
    if not roster.empty:
        roster = roster.drop_duplicates("driver_number")
    driver = roster.loc[roster["driver_number"].eq(focus)] if focus is not None and not roster.empty else roster.iloc[:0]
    focus = focus if not driver.empty else None
    available_until = replay_decision_time(session["scheduled_end_utc"], session_table(key, "laps", None))
    loss = None
    if not public:
        try:
            loss = load_pit_loss(meeting_name, meeting["location"], circuit["circuit_name"], country)
        except PitLossConfigError:
            pass
    racing = session["session_name"].casefold() in {"race", "sprint"}
    require_positions = not public or racing
    required = tuple(name for name in REPLAY_REQUIRED_ENDPOINTS if require_positions or name != "position")
    _, manifest = select_session_manifest(key, required)
    base = reconstructed_view(
        season, meeting_key, meeting["circuit_id"], key, focus, available_until.isoformat(),
        loss, manifest, manifest.stat().st_mtime_ns, require_positions,
    )
    observations = cut(session_table(key, "weather", None), available_until)
    control = cut(session_table(key, "race_control", None), available_until)
    pits = cut(session_table(key, "pit", None), available_until)
    forecasts, historical_forecasts = [], []
    if calculation_dir is None and not public:
        try:
            forecasts, historical_forecasts = replay_weather_forecasts(
                load_forecast(key), pd.Timestamp(base["race_start"]), available_until,
            )
        except DashboardDataError:
            pass
    try:
        strategy = load_race_strategy(key, focus, manifest_dir=calculation_dir) if focus is not None and not public else None
    except DashboardDataError:
        strategy = None
    stints = visible_events(session_table(key, "stints", None), available_until)
    stint_releases = {
        (row.driver_number, row.stint_number): row.release.isoformat()
        for row in stints.itertuples()
    }
    strategy_cutoff = min(available_until, pd.Timestamp(base["race_end"])) if calculation_dir is not None else available_until
    return {
        **base,
        "focus_driver": focus,
        "timed_facts": True,
        "show_race_order": not public or racing,
        "focus_acronym": base["focus_acronym"] if focus is not None else None,
        "focus_team": str(driver.iloc[0]["team_name"]) if focus is not None else None,
        "tyre_stints": [
            {**row, "available_at": stint_releases[(row["driver"], row["stint"])]}
            for row in stint_history_payload(stints)
        ],
        "team_radio": replay_radio(key, roster, available_until) if include_radio and calculation_dir is None else [],
        "meeting": {"name": meeting_name, "location": str(meeting["location"]), "circuit": circuit["circuit_name"]},
        "session": {"name": session["session_name"], "start": timestamp(session["scheduled_start_utc"]), "end": available_until.isoformat()},
        "weather_observations": weather_records(observations),
        "forecasts": forecasts,
        "historical_forecasts": historical_forecasts,
        "race_control": race_control_records(control),
        "pits": pit_records(pits),
        "pit_loss_source": loss.source_asset if loss and calculation_dir is None else None,
        "pit_loss_assumption": loss.neutralized_basis if loss else None,
        "strategy_recommendations": [
            row for row in strategy_records(strategy.recommendations)
            if pd.Timestamp(row["decision_time"]) <= strategy_cutoff
        ] if strategy else [],
        "strategy_evaluations": [
            row for row in strategy_evaluations(strategy.evaluations)
            if pd.Timestamp(row["revealed_at"]) <= strategy_cutoff
        ] if strategy else [],
        "strategy_availability": strategy.snapshot.get("status", "unavailable") if strategy else "unavailable",
    }


LAYOUT = """
html, body { height: 100%; margin: 0; overflow: hidden; color-scheme: dark; font-family: system-ui, sans-serif; color: #eef0f4; background: #101116; }
[hidden] { display: none !important; }
.relive-shell { height: 100%; display: grid; grid-template-rows: auto minmax(0, 1fr) 48px; }
.topbar { height: auto; display: block; }
.home, .event-heading { display: none; }
.weather-strip { grid-template-columns: minmax(125px, 1fr) minmax(0, 4fr); gap: 5px; padding: 6px; }
.weather-current, .forecast-tile { padding: 6px; }
.weather-primary, .tile-primary { margin-top: 2px; font-size: 15px; }
.weather-secondary, .tile-secondary { margin-top: 2px; font-size: 10px; }
.weather-attribution { font-size: 9px; }
.forecast-grid { gap: 5px; }
.dashboard-grid { height: auto; min-height: 0; grid-template-columns: minmax(172px, .75fr) minmax(180px, 1.4fr) minmax(187px, .8fr); gap: 7px; padding: 7px; }
.race-summary { padding: 6px; }
.position-row { grid-template-columns: 10px 16px 3px 26px minmax(30px, 1fr) auto; gap: 4px; padding-inline: 5px; }
.list-title { grid-template-columns: 66px minmax(0, 1fr) auto; padding-inline: 5px; }
.tyre-history { gap: 3px; flex-wrap: wrap; }
.tyre-icon { width: 12px; height: 12px; flex-basis: 12px; }
.right-panel > .strategy-card { flex: 1 1 auto; min-height: 0; }
.right-panel > .events-title { flex-basis: 28px; }
.events-title { height: 29px; }
.radio-panel { flex: 1; }
.playback { height: 48px; grid-template-columns: 65px auto minmax(40px, 1fr) 85px; gap: 8px; padding: 5px 7px; }
.play { white-space: nowrap; padding-inline: 5px; font-size: 11px; }
.speed { width: 32px; }
.notice { margin: 20px; font-size: 13px; }
.side-tabs, .page-controls { display: flex; padding: 4px; gap: 3px; border-bottom: 1px solid #ffffff20; }
.side-tabs button, .page-controls button { flex: 1; min-height: 20px; padding: 2px 3px; background: #ffffff10; border: 1px solid #ffffff18; border-radius: 5px; color: inherit; font-size: 10px; cursor: pointer; }
.side-tabs button[aria-pressed=true] { border-color: #e5606a; }
.page-controls span { font-size: 10px; align-self: center; padding-inline: 2px; }
.left-panel { grid-template-rows: auto 26px minmax(0, 1fr) auto; }
.positions, .events, .radio-clips { overflow: hidden; }
@media (max-width: 700px) {
  .dashboard-grid { grid-template-columns: minmax(136px, .68fr) minmax(116px, 1fr) minmax(140px, .72fr); }
  .weather-current, .forecast-tile { padding: 4px; }
  .weather-secondary, .tile-secondary { line-height: 1.15; }
}
@media (max-width: 570px) {
  .relive-shell { grid-template-rows: auto minmax(0, 1fr) 70px; }
  .forecast-grid { grid-template-columns: none; grid-auto-flow: column; grid-auto-columns: minmax(100px, 1fr); overflow-x: auto; }
  .dashboard-grid { grid-template-columns: minmax(0, 1fr); grid-auto-rows: max-content; overflow-y: auto; }
  .centre-panel { grid-row: 1; height: 280px; }
  .left-panel, .right-panel { height: 320px; }
  .playback { height: 70px; grid-template-columns: auto minmax(0, 1fr) auto; grid-template-rows: auto auto; }
  .timeline { grid-area: 2 / 1 / 3 / -1; margin: 0; }
}
"""

BOOT = """
const query = selector => document.querySelector(selector);
function paginate(container, height) {
  const controls = document.createElement('div');
  controls.className = 'page-controls';
  const previous = document.createElement('button');
  const label = document.createElement('span');
  const next = document.createElement('button');
  previous.textContent = 'Previous';
  next.textContent = 'Next';
  controls.append(previous, label, next);
  container.after(controls);
  let page = 0;
  const update = () => {
    const items = [...container.children];
    const size = Math.max(1, Math.floor(container.clientHeight / height));
    const pages = Math.max(1, Math.ceil(items.length / size));
    page = Math.min(page, pages - 1);
    label.textContent = (page + 1) + ' / ' + pages;
    previous.disabled = page === 0;
    next.disabled = page === pages - 1;
    items.forEach((item, index) => { item.hidden = index < page * size || index >= (page + 1) * size; });
  };
  new ResizeObserver(update).observe(container);
  new MutationObserver(update).observe(container, {childList: true});
  previous.onclick = () => { page--; update(); };
  next.onclick = () => { page++; update(); };
  return controls;
}

fetch(target).then(async response => {
  if (!response.ok) throw new Error('Replay is unavailable.');
  const json = compressed ? new Response(response.body.pipeThrough(new DecompressionStream('gzip'))) : response;
  const data = await json.json();
  if (publicView && params.has('focus')) {
    const focus = Number(params.get('focus'));
    const frame = data.frames.find(frame => frame.cars.some(car => car[0] === focus));
    const car = frame?.cars.find(car => car[0] === focus);
    if (car) {
      data.focus_driver = focus;
      data.focus_acronym = car[1];
    }
  }
  data.start_at_end = params.get('end') === '1';
  query('.notice').hidden = true;
  query('.relive-shell').hidden = false;
  mount({data, parentElement: document.body, setTriggerValue: name => {
    window.parent.postMessage({type: 'f1-relive', action: name}, location.origin);
  }});
  const radioPage = paginate(query('.radio-clips'), 63);
  const controlPage = paginate(query('.events'), 59);
  paginate(query('.positions'), 26);
  if (data.focus_driver == null) {
    query('.strategy-state').textContent = 'No driver selected';
    query('.strategy-detail').textContent = 'Select a focus driver to view their saved race strategy.';
  }
  const panel = query('.right-panel');
  if (publicView) query('.strategy-card').hidden = true;
  const groups = [['Race control', [query('.right-panel > .events-title'), query('.events'), controlPage]]];
  if (!publicView) groups.unshift(['Strategy', [query('.strategy-card')]]);
  groups.push(['Team radio', [query('.radio-panel')]]);
  radioPage.classList.add('radio-pages');
  const tabs = document.createElement('div');
  tabs.className = 'side-tabs';
  panel.prepend(tabs);
  groups.forEach(([name, elements], index) => {
    const button = document.createElement('button');
    button.textContent = name;
    tabs.append(button);
    button.onclick = () => {
      groups.forEach(([, nodes], i) => nodes.forEach(node => { node.hidden = i !== index; }));
      [...tabs.children].forEach((tab, i) => tab.setAttribute('aria-pressed', String(i === index)));
    };
  });
  tabs.children[publicView || data.focus_driver != null ? 0 : 1].click();
}).catch(error => { query('.notice').textContent = error.message || 'Replay is unavailable.'; });
"""


def replay_document(*, static_session: int | None = None, compressed: bool = False) -> str:
    suffix = ".json.gz" if compressed else ".json"
    source = f"'./{static_session}{suffix}'" if static_session is not None else "'/api/re-live-data?' + params"
    boot = (
        "const params = new URLSearchParams(location.search);"
        f"const target = {source}; const publicView = {str(static_session is not None).lower()};"
        f"const compressed = {str(compressed).lower()};"
    )
    return (
        '<!doctype html><html lang="en"><meta charset="utf-8"><title>Re-Live</title>'
        f"<style>{CSS}{LAYOUT}</style><body><p class='notice' role='status'>Building historical replay…</p>"
        f"{HTML.replace('class="relive-shell"', 'class="relive-shell" hidden', 1)}"
        f"<script type='module'>{JS.replace('export default function(component)', 'function mount(component)', 1)}{boot}{BOOT}</script></body></html>"
    )
