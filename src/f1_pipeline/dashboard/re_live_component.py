# AI assistance: Anthropic Claude
# Scope: Unified wind units and interpolated hourly forecast in the Re-Live view.
from __future__ import annotations

from collections.abc import Callable
from functools import cache
from typing import Any

from f1_pipeline.dashboard.replay_radio_component import RADIO_JS

HTML = """
<div class="relive-shell">
  <header class="topbar">
    <button class="home" type="button">f1<span>-</span>strat</button>
    <div class="event-heading">
      <strong class="event-name"></strong>
      <span class="event-detail"></span>
    </div>
    <section class="weather-strip">
      <div class="weather-current"></div>
      <div class="forecast-grid"></div>
      <label class="forecast-comparison" hidden><input class="forecast-archive" type="checkbox"> Archived Open-Meteo forecast <span>Historical model comparison · release time estimated</span></label>
      <div class="weather-attribution">
        Observations: <a href="https://openf1.org/" target="_blank" rel="noopener noreferrer">OpenF1</a> ·
        Forecasts: <a href="https://open-meteo.com/" target="_blank" rel="noopener noreferrer">Open-Meteo.com</a> ·
        <a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noopener noreferrer">CC BY 4.0</a> (forecasts) ·
        Hourly forecasts interpolated where needed, wind converted to m/s.
      </div>
    </section>
  </header>
  <div class="dashboard-grid">
    <aside class="panel left-panel">
      <div class="race-summary"></div>
      <div class="list-title"><span>Position</span><span>Tyres</span><span>Gap</span></div>
      <div class="positions"></div>
    </aside>
    <main class="centre-panel">
      <nav class="view-tabs">
        <button class="tab active" data-view="circle" type="button">Circle of Doom</button>
        <button class="tab" data-view="track" type="button">Track</button>
      </nav>
      <section class="track-panel">
        <svg class="track-svg" viewBox="-1.35 -1.2 2.7 2.4" role="img" aria-label="Race replay">
          <polyline class="track-shadow"></polyline>
          <polyline class="track-line"></polyline>
          <g class="start-line"></g>
          <path class="pit-link"></path>
          <g class="projection-layer"></g>
          <g class="cars-layer"></g>
        </svg>
        <div class="projection-copy"></div>
        <div class="geometry-label"></div>
      </section>
    </main>
    <aside class="panel right-panel">
      <section class="strategy-card">
        <div class="strategy-heading"><span>Race strategy</span><span class="strategy-state"></span></div>
        <div class="strategy-action"></div>
        <div class="strategy-detail"></div>
        <div class="strategy-plan"></div>
        <div class="strategy-reason"></div>
        <div class="strategy-actual"></div>
      </section>
      <section class="radio-panel" aria-label="Team radio">
        <div class="events-title"><span>Team radio</span><button class="radio-archive" type="button" hidden>Post-session radio</button></div>
        <div class="radio-controls">
          <label>Filter <select class="radio-filter"><option value="all">All drivers</option><option value="team">Driver and team</option><option value="driver">Driver only</option></select></label>
          <label><input class="radio-auto" type="checkbox"> Auto radio</label>
          <button class="radio-mute" type="button" aria-pressed="false">Mute</button>
          <button class="radio-skip" type="button" disabled>Skip</button>
          <label>Volume <input class="radio-volume" type="range" min="0" max="1" step="0.05" value="0.65"></label>
        </div>
        <div class="radio-status" role="status"></div>
        <div class="radio-clips"></div>
        <audio class="radio-audio" preload="none"></audio>
      </section>
      <div class="events-title"><span>Race Control</span><span class="event-count"></span></div>
      <div class="events"></div>
    </aside>
  </div>
  <footer class="playback">
    <button class="play" type="button">▶ Play</button>
    <div class="speed-controls">
      <button class="speed active" data-speed="1" type="button">1×</button>
      <button class="speed" data-speed="2" type="button">2×</button>
      <button class="speed" data-speed="5" type="button">5×</button>
      <button class="speed" data-speed="10" type="button">10×</button>
    </div>
    <input class="timeline" type="range" min="0" value="0" step="1" aria-label="Replay time">
    <span class="clock"></span>
  </footer>
  <div class="notification" role="status"></div>
</div>
"""

CSS = """
:host { display: block; color: #f4f7fb; font-family: Inter, ui-sans-serif, system-ui, sans-serif; }
* { box-sizing: border-box; }
button { font: inherit; }
.relive-shell { height: 920px; overflow: hidden; border: 1px solid #2b313b; border-radius: 14px; background: #090b0f; color: #f4f7fb; position: relative; }
.topbar { height: 156px; display: grid; grid-template-columns: 118px 270px minmax(0, 1fr); align-items: stretch; border-bottom: 1px solid #2b313b; background: #0e1117; }
.home { margin: 12px; padding: 0; border: 0; background: transparent; color: #f5f6f8; font-size: 21px; font-weight: 850; white-space: nowrap; cursor: pointer; text-align: left; }
.home span { color: #f04e53; }
.event-heading { display: flex; min-width: 0; flex-direction: column; justify-content: center; gap: 6px; padding: 12px 16px; border-left: 1px solid #242a33; }
.event-name { overflow: hidden; font-size: 18px; text-overflow: ellipsis; white-space: nowrap; }
.event-detail { color: #9aa4b2; font-size: 12px; }
.weather-strip { display: grid; grid-template-columns: 220px minmax(0, 1fr); grid-template-rows: minmax(0, 1fr) auto; gap: 4px 8px; padding: 10px; min-width: 0; }
.weather-attribution { grid-column: 1 / -1; color: #9aa4b2; font-size: 10px; line-height: 1.3; }
.forecast-comparison:not([hidden]) { display: flex; flex-wrap: wrap; align-items: center; gap: 5px; grid-column: 1 / -1; color: #a7ddff; font-size: 11px; }
.forecast-comparison span { color: #9aa4b2; }
.weather-attribution a { color: #8fd8ff; text-decoration: underline; }
.weather-current, .forecast-tile { border: 1px solid #2a313c; border-radius: 9px; background: #151922; }
.weather-current { padding: 10px 12px; }
.weather-title, .tile-title { color: #9aa4b2; font-size: 10px; font-weight: 750; letter-spacing: .08em; text-transform: uppercase; }
.weather-primary { margin-top: 7px; font-size: 20px; font-weight: 800; }
.weather-secondary, .tile-secondary { margin-top: 4px; color: #c3cad4; font-size: 11px; line-height: 1.4; }
.forecast-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; min-width: 0; }
.forecast-tile { min-width: 0; padding: 9px 10px; }
.tile-primary { margin-top: 7px; font-size: 17px; font-weight: 800; }
.dashboard-grid { height: 688px; display: grid; grid-template-columns: 285px minmax(600px, 1fr) 320px; gap: 10px; padding: 10px; }
.panel, .centre-panel { min-width: 0; overflow: hidden; border: 1px solid #292f39; border-radius: 10px; background: #10141b; }
.left-panel { display: grid; grid-template-rows: auto 26px minmax(0, 1fr); }
.race-summary { padding: 12px; border-bottom: 1px solid #292f39; }
.race-live { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.lap { font-size: 22px; font-weight: 850; }
.status { border-radius: 999px; padding: 4px 9px; background: #1f7a46; color: white; font-size: 10px; font-weight: 800; letter-spacing: .05em; }
.status.neutralized { background: #a27100; }
.status.stopped { background: #a92323; }
.focus-copy { margin-top: 7px; color: #8fd8ff; font-size: 12px; }
.list-title { display: grid; grid-template-columns: 93px minmax(0, 1fr) auto; align-items: center; gap: 5px; padding: 5px 10px; color: #7f8a99; font-size: 10px; font-weight: 750; letter-spacing: .08em; text-transform: uppercase; }
.positions { overflow-y: auto; scrollbar-width: thin; scrollbar-color: #46505e transparent; }
.position-row { min-height: 25px; display: grid; grid-template-columns: 12px 24px 5px 38px minmax(70px, 1fr) auto; align-items: center; gap: 5px; padding: 3px 9px; border-top: 1px solid #1e242d; font-size: 11px; will-change: transform; }
.position-row.focus { background: rgba(78, 184, 235, .14); }
.position-row.inactive { opacity: .48; filter: grayscale(.65); }
.position-change { width: 12px; color: transparent; font-size: 11px; font-weight: 900; line-height: 1; text-align: center; }
.position-change.gained { color: #21a366; animation: position-signal .7s ease both; }
.position-change.lost { color: #e10600; animation: position-signal .7s ease both; }
.position-number { color: #8c96a5; text-align: right; }
.team-mark { width: 5px; height: 17px; border-radius: 4px; }
.driver-code { font-weight: 850; }
.tyre-history { display: flex; min-width: 0; align-items: center; justify-content: flex-start; gap: 4px; }
.tyre-icon { position: relative; width: 15px; height: 15px; flex: 0 0 15px; border: 3px solid var(--tyre-colour); border-radius: 50%; background: #080a0e; cursor: help; box-shadow: inset 0 0 0 1px rgba(255,255,255,.12); }
.tyre-icon::after { content: ''; position: absolute; inset: 3px; border-radius: 50%; background: #202631; }
.tyre-icon.active { box-shadow: 0 0 0 2px #8fd8ff, 0 0 7px rgba(143,216,255,.55), inset 0 0 0 1px rgba(255,255,255,.2); }
.tyre-icon:focus-visible { outline: 2px solid #f4f7fb; outline-offset: 2px; }
.tyre-unavailable { color: #66717f; font-size: 10px; }
.gap { color: #d9dee6; font-variant-numeric: tabular-nums; }
.pit-badge { border-radius: 4px; padding: 2px 4px; background: #735a00; color: #ffe182; font-size: 8px; font-weight: 850; }
.out-badge { color: #a3abb6; font-size: 8px; font-weight: 850; letter-spacing: .08em; }
.centre-panel { display: grid; grid-template-rows: 40px minmax(0, 1fr); }
.view-tabs { display: flex; justify-content: center; gap: 6px; padding: 6px; border-bottom: 1px solid #292f39; }
.tab, .speed, .play { border: 1px solid #343c49; border-radius: 7px; background: #161b24; color: #c9d0da; cursor: pointer; }
.tab { padding: 5px 16px; font-size: 11px; font-weight: 750; }
.tab.active, .speed.active { border-color: #4eb8eb; background: rgba(78, 184, 235, .14); color: #8fd8ff; }
.tab:disabled { cursor: not-allowed; opacity: .38; }
.track-panel { position: relative; min-height: 0; }
.track-svg { width: 100%; height: 100%; overflow: visible; }
.track-shadow { fill: none; stroke: #050608; stroke-linecap: round; stroke-linejoin: round; stroke-width: .12; }
.track-line { fill: none; stroke: #5c6674; stroke-linecap: round; stroke-linejoin: round; stroke-width: .072; }
.pit-link { fill: none; stroke: #8fd8ff; stroke-dasharray: .025 .025; stroke-linecap: round; stroke-width: .018; }
.projection-copy { position: absolute; right: 12px; bottom: 12px; max-width: 280px; padding: 7px 9px; border: 1px solid rgba(143, 216, 255, .35); border-radius: 7px; background: rgba(7, 15, 22, .82); color: #bceaff; font-size: 10px; text-align: right; }
.geometry-label { position: absolute; left: 12px; bottom: 12px; color: #727d8b; font-size: 9px; }
.right-panel { display: flex; flex-direction: column; }
.right-panel > .strategy-card { flex: 0 0 226px; }
.right-panel > .events-title { flex: 0 0 42px; }
.right-panel > .events { flex: 1 1 175px; }
.radio-panel { flex: 1 1 230px; min-height: 0; display: flex; flex-direction: column; }
.radio-panel button, .radio-panel select { border: 1px solid #343c49; border-radius: 5px; background: #161b24; color: #eef3f8; padding: 3px 6px; cursor: pointer; font-size: 11px; }
.radio-panel button:disabled { opacity: .5; cursor: default; }
.radio-controls { padding: 7px 10px 4px; display: flex; gap: 5px 8px; align-items: center; flex-wrap: wrap; font-size: 11px; color: #c9d0da; }
.radio-controls label { display: inline-flex; gap: 4px; align-items: center; }
.radio-volume { width: 55px; accent-color: #4eb8eb; }
.radio-status { padding: 0 10px; color: #8fd8ff; font-size: 11px; }
.radio-clips { flex: 1; min-height: 0; overflow-y: auto; padding: 4px 10px; }
.radio-clip { padding: 5px 0; border-top: 1px solid #232a34; font-size: 11px; color: #c9d0da; }
.radio-clip > span { margin-left: 6px; }
.radio-transcript { padding-top: 4px; line-height: 1.4; color: #eef3f8; white-space: pre-wrap; overflow-wrap: anywhere; }
.radio-transcript small { color: #a4b0bf; }
.strategy-card { overflow: hidden; padding: 11px 12px; border-bottom: 1px solid #292f39; background: #111720; }
.strategy-heading { display: flex; align-items: center; justify-content: space-between; color: #9aa4b2; font-size: 10px; font-weight: 800; letter-spacing: .08em; text-transform: uppercase; }
.strategy-state { border-radius: 999px; padding: 2px 6px; background: #26303d; color: #b8c2cf; font-size: 8px; }
.strategy-action { margin-top: 9px; color: #8fd8ff; font-size: 20px; font-weight: 900; }
.strategy-detail { margin-top: 4px; color: #d9e0e9; font-size: 11px; line-height: 1.4; }
.strategy-plan { display: flex; overflow: hidden; gap: 5px; margin-top: 8px; }
.strategy-stint { min-width: 0; border: 1px solid #343d49; border-radius: 5px; padding: 3px 5px; color: #cbd3dd; font-size: 9px; white-space: nowrap; }
.strategy-reason { margin-top: 7px; color: #929eac; font-size: 9px; line-height: 1.35; }
.strategy-actual { margin-top: 7px; border-top: 1px solid #29313c; padding-top: 6px; color: #d0d7e0; font-size: 9px; }
.strategy-actual.match { color: #65d18b; }
.strategy-actual.miss { color: #ff8f87; }
.events-title { height: 42px; display: flex; align-items: center; justify-content: space-between; padding: 0 12px; border-bottom: 1px solid #292f39; font-size: 12px; font-weight: 800; }
.event-count { color: #788391; font-size: 10px; font-weight: 600; }
.events { height: 100%; min-height: 0; overflow-y: auto; padding: 5px 9px; scrollbar-width: thin; scrollbar-color: #46505e transparent; }
.event-row { padding: 8px 4px; border-bottom: 1px solid #232a34; }
.event-meta { display: flex; justify-content: space-between; gap: 6px; color: #7f8a99; font-size: 9px; }
.event-message { margin-top: 3px; color: #d7dde6; font-size: 10px; line-height: 1.35; }
.event-flag { color: #ffd35c; font-weight: 800; }
.empty { padding: 16px 8px; color: #737e8d; font-size: 11px; text-align: center; }
.playback { height: 76px; display: grid; grid-template-columns: 88px 190px minmax(0, 1fr) 88px; align-items: center; gap: 12px; padding: 10px 16px; border-top: 1px solid #2b313b; background: #0e1117; }
.play { height: 34px; color: #eef3f8; font-weight: 750; }
.speed-controls { display: flex; gap: 5px; }
.speed { width: 42px; height: 29px; font-size: 10px; font-weight: 750; }
.timeline { width: 100%; accent-color: #e10600; cursor: pointer; }
.clock { font-size: 11px; font-variant-numeric: tabular-nums; text-align: right; }
.notification { position: absolute; left: 50%; bottom: 88px; max-width: 650px; transform: translateX(-50%) translateY(12px); opacity: 0; pointer-events: none; border: 1px solid #e2b53d; border-radius: 8px; background: rgba(24, 20, 8, .96); color: #ffe38a; padding: 10px 18px; font-size: 12px; font-weight: 800; text-align: center; transition: opacity .18s ease, transform .18s ease; }
.notification.visible { transform: translateX(-50%) translateY(0); opacity: 1; }
@keyframes position-signal { 0% { opacity: 0; transform: scale(.65); } 18%, 72% { opacity: 1; transform: scale(1); } 100% { opacity: 0; transform: scale(1.15); } }
@media (prefers-reduced-motion: reduce) { .position-change.gained, .position-change.lost { animation: none; opacity: 1; } }
@media (max-width: 1450px) { .dashboard-grid { grid-template-columns: 250px minmax(520px, 1fr) 285px; } .topbar { grid-template-columns: 105px 230px minmax(0, 1fr); } }
"""

JS = RADIO_JS + """
const mounted = new WeakMap()

export default function(component) {
  const { data, parentElement, setTriggerValue } = component
  const previous = mounted.get(parentElement)
  if (previous) previous()
  const shell = parentElement.querySelector('.relive-shell')
  if (!shell || !data || !Array.isArray(data.frames) || data.frames.length === 0) return
  const query = (selector) => parentElement.querySelector(selector)
  const queryAll = (selector) => Array.from(parentElement.querySelectorAll(selector))
  const escapeHtml = (value) => String(value ?? '').replace(/[&<>'"]/g, character => ({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[character]))
  const finite = (value) => value !== null && value !== undefined && value !== '' && Number.isFinite(Number(value))
  const formatTime = (value, seconds = true) => `${new Date(value).toLocaleTimeString('en-GB', {hour:'2-digit', minute:'2-digit', second:seconds ? '2-digit' : undefined, timeZone:'UTC'})} UTC`
  const frames = data.frames
  const frameTimes = frames.map(frame => Date.parse(frame.date))
  const startTime = frameTimes[0]
  const endTime = frameTimes[frameTimes.length - 1]
  const frameInterval = Number(data.frame_seconds) > 0 ? Number(data.frame_seconds) * 1000 : (frameTimes[1] ?? startTime) - startTime
  const sessionEnd = Date.parse(data.session?.end || data.race_end)
  const events = Array.isArray(data.race_control) ? data.race_control.map(event => ({...event, time: Date.parse(event.event_time), visibleTime: Math.max(Date.parse(event.event_time), Number(event.available_at_ms))})).filter(event => Number.isFinite(event.time) && Number.isFinite(event.visibleTime)).sort((a, b) => a.visibleTime - b.visibleTime) : []
  const pits = Array.isArray(data.pits) ? data.pits.map(pit => ({...pit, entry: Date.parse(pit.entry_time), exit: Date.parse(pit.exit_time || pit.event_time), available: Date.parse(pit.available_at)})).filter(pit => Number.isFinite(pit.entry) && Number.isFinite(pit.exit) && pit.entry <= pit.exit).sort((a, b) => a.entry - b.entry) : []
  const observations = Array.isArray(data.weather_observations) ? data.weather_observations.map(row => ({...row, time: Date.parse(row.event_time), available: Date.parse(row.available_at || row.event_time)})).filter(row => Number.isFinite(row.time) && Number.isFinite(row.available)).sort((a, b) => a.time - b.time) : []
  const parseForecasts = rows => Array.isArray(rows) ? rows.map(row => ({...row, valid: Date.parse(row.valid_time), available: Date.parse(row.available_at), initialized: Date.parse(row.run_initialized_at), windSpeedMs: finite(row.wind_speed) ? Number(row.wind_speed) / 3.6 : null, rainValue: finite(row.rain) ? Number(row.rain) : finite(row.precipitation) ? Number(row.precipitation) : null})).filter(row => Number.isFinite(row.valid) && Number.isFinite(row.available)).sort((a, b) => a.valid - b.valid) : []
  const forecasts = parseForecasts(data.forecasts)
  const historicalForecasts = parseForecasts(data.historical_forecasts)
  const comparison = query('.forecast-archive')
  query('.forecast-comparison').hidden = !historicalForecasts.length
  comparison.onchange = () => renderWeather(currentTime)
  const strategies = Array.isArray(data.strategy_recommendations) ? data.strategy_recommendations.map(row => ({...row, time: Date.parse(row.decision_time)})).filter(row => Number.isFinite(row.time)).sort((a, b) => a.time - b.time) : []
  const strategyEvaluations = Array.isArray(data.strategy_evaluations) ? data.strategy_evaluations.map(row => ({...row, reveal: Date.parse(row.revealed_at)})).filter(row => Number.isFinite(row.reveal)).sort((a, b) => a.reveal - b.reveal) : []
  const tyreStints = new Map()
  for (const stint of Array.isArray(data.tyre_stints) ? data.tyre_stints : []) {
    const driver = Number(stint.driver)
    if (!Number.isFinite(driver) || !finite(stint.start_lap)) continue
    if (!tyreStints.has(driver)) tyreStints.set(driver, [])
    tyreStints.get(driver).push(stint)
  }
  for (const stints of tyreStints.values()) stints.sort((left, right) => Number(left.start_lap) - Number(right.start_lap) || Number(left.stint) - Number(right.stint))
  let currentTime = startTime
  let speed = 1
  let playing = false
  let animationId = null
  let lastWallTime = null
  let view = 'circle'
  let panelFrameIndex = -1
  let lastPanelSecond = -1
  let notificationTimer = null
  let priorRaceTime = startTime
  let previousPositions = new Map()
  let lastPositionRenderTime = null
  const positionAnimations = new Map()
  const positionSignals = new Map()
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  const timeline = query('.timeline')
  const playButton = query('.play')
  const radio = mountRadio({query, data, escapeHtml, formatTime, isPlaying: () => playing})
  const archiveButton = query('.radio-archive')
  archiveButton.onclick = () => {
    if (currentTime < endTime) return
    radio.clear()
    setTriggerValue('radio_archive', Date.now())
  }
  query('.strategy-card').hidden = data.focus_driver == null
  const trackButton = query('[data-view="track"]')
  timeline.max = String(Math.max(1, Math.round((endTime - startTime) / 1000)))
  query('.event-name').textContent = data.meeting?.name || 'Race Re-Live'
  query('.event-detail').textContent = [data.session?.name, data.meeting?.location, data.focus_acronym ? `Focus: ${data.focus_acronym}` : null].filter(Boolean).join(' · ')
  if (!data.geometries?.track) trackButton.disabled = true

  function frameIndexAt(time) {
    let low = 0
    let high = frameTimes.length - 1
    while (low < high) {
      const middle = Math.ceil((low + high) / 2)
      if (frameTimes[middle] <= time) low = middle
      else high = middle - 1
    }
    return low
  }

  function pointAtProgress(points, progress) {
    const wrapped = ((progress % 1) + 1) % 1
    const segments = points.length - 1
    const position = wrapped * segments
    const index = Math.min(Math.floor(position), segments - 1)
    const fraction = position - index
    return [
      points[index][0] + (points[index + 1][0] - points[index][0]) * fraction,
      -(points[index][1] + (points[index + 1][1] - points[index][1]) * fraction),
    ]
  }

  function interpolateProgress(from, to, fraction) {
    let delta = to - from
    if (delta < -0.5) delta += 1
    if (delta > 0.5) delta -= 1
    delta = Math.max(0, delta)
    return ((from + delta * fraction) % 1 + 1) % 1
  }

  function geometry() {
    return data.geometries?.[view] || data.geometries.circle
  }

  function drawGeometry() {
    const selected = geometry()
    const pointText = selected.points.map(point => `${point[0]},${-point[1]}`).join(' ')
    query('.track-shadow').setAttribute('points', pointText)
    query('.track-line').setAttribute('points', pointText)
    const start = pointAtProgress(selected.points, 0)
    const step = 1 / Math.max(1, selected.points.length - 1)
    const before = pointAtProgress(selected.points, 1 - step)
    const after = pointAtProgress(selected.points, step)
    const tangentX = after[0] - before[0]
    const tangentY = after[1] - before[1]
    const tangentLength = Math.hypot(tangentX, tangentY)
    const normalX = tangentLength > 0 ? -tangentY / tangentLength : 0
    const normalY = tangentLength > 0 ? tangentX / tangentLength : 1
    query('.start-line').innerHTML = `<line x1="${start[0] - normalX * .06}" y1="${start[1] - normalY * .06}" x2="${start[0] + normalX * .06}" y2="${start[1] + normalY * .06}" stroke="#f4f7fb" stroke-width=".018" />`
    query('.geometry-label').textContent = selected.label || ''
  }

  function activePitDrivers(time) {
    const active = new Set()
    for (const pit of pits) {
      if (pit.entry > time) break
      if ((!data.timed_facts || pit.available <= time) && time < pit.exit) active.add(Number(pit.driver_number))
    }
    return active
  }

  function tyreHistory(driver, currentLap, inactive, time) {
    const compounds = {
      SOFT: {label: 'Soft', colour: '#e10600'},
      MEDIUM: {label: 'Medium', colour: '#ffd12f'},
      HARD: {label: 'Hard', colour: '#f4f4f4'},
      INTERMEDIATE: {label: 'Intermediate', colour: '#35b759'},
      WET: {label: 'Wet', colour: '#2696ff'},
    }
    const visible = (tyreStints.get(driver) || []).filter(stint => Number(stint.start_lap) <= currentLap
      && (!data.timed_facts || Date.parse(stint.available_at) <= time))
    if (!visible.length) return '<span class="tyre-unavailable" title="Tyre data unavailable">-</span>'
    return visible.map((stint, index) => {
      const compound = String(stint.compound || 'UNKNOWN').toUpperCase()
      const style = compounds[compound] || {label: 'Unknown compound', colour: '#7f8a99'}
      const startLap = Number(stint.start_lap)
      const endLap = finite(stint.end_lap) && (!data.timed_facts || Number(stint.end_lap) <= currentLap) ? Number(stint.end_lap) : null
      const active = !inactive && index === visible.length - 1 && (endLap == null || currentLap <= endLap)
      const usedThrough = active ? currentLap : endLap
      const length = usedThrough == null ? null : Math.max(1, usedThrough - startLap + 1)
      const lengthText = length == null ? 'Length unavailable' : `${length} ${length === 1 ? 'lap' : 'laps'}${active ? ' so far' : ''}`
      const rangeText = active ? `Lap ${startLap} - active` : endLap == null ? `From lap ${startLap}` : `Laps ${startLap}-${endLap}`
      const ageText = finite(stint.tyre_age_at_start) ? ` - tyre age at start: ${Number(stint.tyre_age_at_start)} laps` : ''
      const title = `${style.label} - stint ${stint.stint} - ${lengthText} - ${rangeText}${ageText}`
      return `<span class="tyre-icon${active ? ' active' : ''}" style="--tyre-colour:${style.colour}" role="img" tabindex="0" aria-label="${escapeHtml(title)}" title="${escapeHtml(title)}"></span>`
    }).join('')
  }

  function drawCars(index, from, to, fraction, time) {
    const frame = frames[index]
    const fromCars = from === index ? null : new Map(frames[from].cars.map(car => [Number(car[0]), car]))
    const toCars = fromCars ? new Map(frames[to].cars.map(car => [Number(car[0]), car])) : null
    const selected = geometry()
    const pitDrivers = activePitDrivers(time)
    const fragments = []
    let focusProgress = null
    for (const car of frame.cars) {
      const driver = Number(car[0])
      // Cars retired by the cross-source rule stay frozen and grey at the
      // place where their position collapse began; other inactive cars stay hidden.
      const retired = Boolean(car[13])
      if ((Boolean(car[12]) && !retired) || !finite(car[5])) continue
      const before = fromCars?.get(driver)
      const after = toCars?.get(driver)
      const smooth = !retired && before && after && !before[12] && !after[12] && !before[13] && !after[13]
        && finite(before[5]) && finite(after[5])
      const progress = smooth ? interpolateProgress(Number(before[5]), Number(after[5]), fraction) : Number(car[5])
      const point = pointAtProgress(selected.points, progress)
      const focus = driver === Number(data.focus_driver)
      if (retired) {
        fragments.push(`<g transform="translate(${point[0]} ${point[1]})" opacity=".75"><circle r="${focus ? '.052' : '.039'}" fill="#5b6270" stroke="${focus ? '#8fd8ff' : '#050608'}" stroke-width="${focus ? '.018' : '.011'}"/><text y="-.055" text-anchor="middle" fill="#c9ced8" font-size=".052" font-weight="800" paint-order="stroke" stroke="#080a0e" stroke-width=".014">${escapeHtml(car[1])} OUT</text></g>`)
        continue
      }
      if (focus) focusProgress = Number(car[5])
      const pitting = pitDrivers.has(driver)
      const colour = /^#?[0-9a-f]{6}$/i.test(String(car[2] || '')) ? `#${String(car[2]).replace('#', '')}` : '#808080'
      fragments.push(`<g transform="translate(${point[0]} ${point[1]})"><circle r="${focus ? '.052' : '.039'}" fill="${escapeHtml(colour)}" stroke="${pitting ? '#ffe182' : focus ? '#8fd8ff' : '#050608'}" stroke-width="${pitting || focus ? '.018' : '.011'}"/><text y="-.055" text-anchor="middle" fill="#f4f7fb" font-size=".052" font-weight="800" paint-order="stroke" stroke="#080a0e" stroke-width=".014">${escapeHtml(car[1])}</text></g>`)
    }
    query('.cars-layer').innerHTML = fragments.join('')
    if (data.focus_driver != null) drawProjection(frame, selected, focusProgress)
  }

  function drawProjection(frame, selected, focusProgress) {
    const copy = query('.projection-copy')
    const layer = query('.projection-layer')
    const link = query('.pit-link')
    if (!frame.projection) {
      layer.innerHTML = ''
      link.setAttribute('d', '')
      const reason = !finite(data.pit_loss_seconds) ? 'Pit-loss projection unavailable for this circuit' : 'Pit-loss projection unavailable without current field gaps'
      copy.textContent = reason
      return
    }
    const projection = frame.projection
    if (!finite(focusProgress) || !finite(frame.reference_lap_time)) return
    const projected = pointAtProgress(selected.points, Number(projection.progress))
    const progressLoss = Number(projection.loss) / Number(frame.reference_lap_time)
    const arc = []
    for (let index = 0; index <= 28; index += 1) arc.push(pointAtProgress(selected.points, Number(focusProgress) - progressLoss * index / 28))
    link.setAttribute('d', arc.map((point, index) => `${index ? 'L' : 'M'} ${point[0]} ${point[1]}`).join(' '))
    layer.innerHTML = `<g transform="translate(${projected[0]} ${projected[1]})"><circle r=".065" fill="#0b1720" stroke="#8fd8ff" stroke-width=".022"/><text y=".018" text-anchor="middle" fill="#bceaff" font-size=".052" font-weight="850">P${escapeHtml(projection.position)}</text></g>`
    const neighbours = [projection.ahead ? `${projection.gap_ahead.toFixed(1)}s behind ${projection.ahead}` : null, projection.behind ? `${projection.gap_behind.toFixed(1)}s ahead of ${projection.behind}` : null].filter(Boolean).join(' · ')
    copy.textContent = `${data.focus_acronym}: immediate stop +${Number(projection.loss).toFixed(1)}s → P${projection.position}${neighbours ? ` · ${neighbours}` : ''}`
  }

  function renderPositions(frame, time) {
    const pitDrivers = activePitDrivers(time)
    const showOrder = data.show_race_order !== false
    const orderColumn = showOrder ? 3 : 0
    const rows = [...frame.cars].sort((left, right) => Number(left[orderColumn]) - Number(right[orderColumn]))
    const container = query('.positions')
    const existingRows = new Map(Array.from(container.querySelectorAll('.position-row')).map(row => [Number(row.dataset.driver), row]))
    const oldTops = new Map(Array.from(existingRows, ([driver, row]) => [driver, row.getBoundingClientRect().top]))
    const trackChanges = lastPositionRenderTime != null && time > lastPositionRenderTime && time - lastPositionRenderTime <= 5000
    const animateOrder = trackChanges && !reducedMotion
    const activeDrivers = new Set()
    for (const car of rows) {
      const driver = Number(car[0])
      const position = Number(car[3])
      const inactive = Boolean(car[12])
      const colour = /^#?[0-9a-f]{6}$/i.test(String(car[2] || '')) ? `#${String(car[2]).replace('#', '')}` : '#808080'
      const currentLap = finite(car[4]) ? Number(car[4]) : Number(frame.lap)
      const previousPosition = previousPositions.get(driver)
      const direction = showOrder && trackChanges && Number.isFinite(previousPosition) && position !== previousPosition ? position < previousPosition ? 'gained' : 'lost' : ''
      if (direction) positionSignals.set(driver, {direction, startedAt: performance.now()})
      let signalState = positionSignals.get(driver)
      const signalAge = signalState ? performance.now() - signalState.startedAt : 0
      if (signalState && signalAge >= 700) {
        positionSignals.delete(driver)
        signalState = null
      }
      const signal = signalState?.direction === 'gained' ? `<span class="position-change gained" style="animation-delay:-${Math.round(signalAge)}ms" role="img" aria-label="Position gained">&#9650;</span>` : signalState?.direction === 'lost' ? `<span class="position-change lost" style="animation-delay:-${Math.round(signalAge)}ms" role="img" aria-label="Position lost">&#9660;</span>` : '<span class="position-change" aria-hidden="true"></span>'
      const row = existingRows.get(driver) || container.ownerDocument.createElement('div')
      row.className = `position-row${driver === Number(data.focus_driver) ? ' focus' : ''}${inactive ? ' inactive' : ''}`
      row.dataset.driver = String(driver)
      row.innerHTML = `${signal}<span class="position-number">${escapeHtml(showOrder ? position : driver)}</span><span class="team-mark" style="background:${escapeHtml(colour)}"></span><span class="driver-code">${escapeHtml(car[1])}</span><span class="tyre-history">${tyreHistory(driver, currentLap, inactive, time)}</span><span class="gap">${showOrder ? inactive ? '<b class="out-badge">OUT</b>' : pitDrivers.has(driver) ? '<b class="pit-badge">PIT</b>' : escapeHtml(car[7]) : ''}</span>`
      container.appendChild(row)
      activeDrivers.add(driver)
      previousPositions.set(driver, position)
    }
    for (const [driver, row] of existingRows) {
      if (activeDrivers.has(driver)) continue
      row.remove()
      previousPositions.delete(driver)
      positionSignals.delete(driver)
    }
    if (animateOrder) {
      for (const row of container.querySelectorAll('.position-row')) {
        const driver = Number(row.dataset.driver)
        const oldTop = oldTops.get(driver)
        if (!Number.isFinite(oldTop)) continue
        const offset = oldTop - row.getBoundingClientRect().top
        if (Math.abs(offset) < 1) continue
        const currentAnimation = positionAnimations.get(driver)
        if (currentAnimation) currentAnimation.cancel()
        const animation = row.animate(
          [{transform: `translateY(${offset}px)`}, {transform: 'translateY(0)'}],
          {duration: 700, easing: 'cubic-bezier(.2,.8,.2,1)'},
        )
        positionAnimations.set(driver, animation)
        const removeAnimation = () => {
          if (positionAnimations.get(driver) === animation) positionAnimations.delete(driver)
        }
        animation.onfinish = removeAnimation
        animation.oncancel = removeAnimation
      }
    } else {
      for (const animation of positionAnimations.values()) animation.cancel()
      positionAnimations.clear()
    }
    lastPositionRenderTime = time
  }

  function renderSummary(frame, time) {
    const status = String(frame.status || 'UNKNOWN')
    const statusClass = ['SC', 'VSC'].includes(status) ? ' neutralized' : ['RED', 'STOPPED'].includes(status) ? ' stopped' : ''
    const viewing = data.focus_driver == null ? 'All drivers' : `Following ${data.focus_acronym || data.focus_driver}`
    query('.race-summary').innerHTML = `<div class="race-live"><span class="lap">Lap ${escapeHtml(frame.lap)}</span><span class="status${statusClass}">${escapeHtml(status)}</span></div><div class="focus-copy">${escapeHtml(viewing)} · ${escapeHtml(formatTime(time))}</div>`
  }

  function latestObservation(time) {
    let selected = null
    for (const row of observations) {
      if (row.time <= time && row.available <= time) selected = row
      if (row.time > time) break
    }
    return selected
  }

  function forecastSnapshot(time, rows) {
    const candidates = rows.filter(row => row.available <= time)
    if (!candidates.length) return []
    const latest = candidates.reduce((best, row) => !best || row.available > best.available || row.available === best.available && row.initialized > best.initialized ? row : best, null)
    return candidates.filter(row => row.snapshot_id === latest.snapshot_id)
  }

  function weatherValue(value, digits, suffix) {
    return finite(value) ? `${Number(value).toFixed(digits)}${suffix}` : 'Unavailable'
  }

  // Open-Meteo only publishes hourly points. A forecast tile for a target
  // between two hourly points is linearly interpolated from its two
  // neighbours instead of snapping forward to the next full hour — wind
  // direction is a circular quantity, so it is blended over the shorter arc
  // rather than interpolated as a plain number.
  function circularMeanDegrees(from, to, fraction) {
    const radiansFrom = Number(from) * Math.PI / 180
    const radiansTo = Number(to) * Math.PI / 180
    const x = Math.cos(radiansFrom) * (1 - fraction) + Math.cos(radiansTo) * fraction
    const y = Math.sin(radiansFrom) * (1 - fraction) + Math.sin(radiansTo) * fraction
    return (Math.atan2(y, x) * 180 / Math.PI + 360) % 360
  }

  function interpolateForecast(snapshot, target) {
    let before = null
    let after = null
    for (const row of snapshot) {
      if (row.valid <= target) before = row
      else if (!after) after = row
    }
    if (!before || !after) return null
    if (after.valid === before.valid) {
      return { valid: before.valid, temperature: before.temperature, rain: before.rainValue, wind_speed: before.windSpeedMs, wind_direction: before.wind_direction, interpolated: false }
    }
    const fraction = Math.max(0, Math.min(1, (target - before.valid) / (after.valid - before.valid)))
    const lerp = (a, b) => finite(a) && finite(b) ? Number(a) + (Number(b) - Number(a)) * fraction : null
    return {
      valid: target,
      temperature: lerp(before.temperature, after.temperature),
      rain: lerp(before.rainValue, after.rainValue),
      wind_speed: lerp(before.windSpeedMs, after.windSpeedMs),
      wind_direction: finite(before.wind_direction) && finite(after.wind_direction) ? circularMeanDegrees(before.wind_direction, after.wind_direction, fraction) : null,
      interpolated: fraction > 0.0001 && fraction < 0.9999,
    }
  }

  function renderWeather(time) {
    const current = latestObservation(time)
    const rainfall = current && finite(current.rainfall) ? Number(current.rainfall) ? 'yes' : 'no' : 'Unavailable'
    query('.weather-current').innerHTML = current ? `<div class="weather-title">Current track weather</div><div class="weather-primary">${escapeHtml(weatherValue(current.air_temperature, 1, ' °C'))} air</div><div class="weather-secondary">Track ${escapeHtml(weatherValue(current.track_temperature, 1, ' °C'))} · Rain ${rainfall}<br>Wind ${escapeHtml(weatherValue(current.wind_speed, 1, ' m/s'))} · ${escapeHtml(weatherValue(current.wind_direction, 0, '°'))}</div>` : '<div class="weather-title">Current track weather</div><div class="weather-primary">Unavailable</div><div class="weather-secondary">No observation released at this replay time</div>'
    const archive = comparison.checked
    const snapshot = forecastSnapshot(time, archive ? historicalForecasts : forecasts)
    const offsets = [[0, 'Now'], [10, '+10 min'], [30, '+30 min'], [60, '+60 min']]
    query('.forecast-grid').innerHTML = offsets.map(([minutes, label]) => {
      const target = time + Number(minutes) * 60000
      const row = target <= sessionEnd ? interpolateForecast(snapshot, target) : null
      const source = archive ? 'Archived · ' : ''
      if (!row) return `<div class="forecast-tile"><div class="tile-title">${source}${label}</div><div class="tile-primary">Unavailable</div><div class="tile-secondary">No session-relevant forecast</div></div>`
      const note = row.interpolated ? ' · interpolated' : ''
      return `<div class="forecast-tile"><div class="tile-title">${source}${label} · ${escapeHtml(formatTime(row.valid, false))}${note}</div><div class="tile-primary">${escapeHtml(weatherValue(row.temperature, 1, ' °C'))}</div><div class="tile-secondary">Rain ${escapeHtml(weatherValue(row.rain, 1, ' mm'))}<br>Wind ${escapeHtml(weatherValue(row.wind_speed, 1, ' m/s'))} · ${escapeHtml(weatherValue(row.wind_direction, 0, '°'))}</div></div>`
    }).join('')
  }

  function visibleEvents(time) {
    return events.filter(event => event.visibleTime <= time)
  }

  function renderEvents(time) {
    const visible = visibleEvents(time)
    query('.event-count').textContent = String(visible.length)
    query('.events').innerHTML = visible.length ? [...visible].reverse().map(event => `<article class="event-row"><div class="event-meta"><span>${escapeHtml(formatTime(event.time))}${event.lap_number == null ? '' : ` · Lap ${escapeHtml(event.lap_number)}`}</span><span class="event-flag">${escapeHtml(event.flag || event.category || '')}</span></div><div class="event-message">${escapeHtml(event.message || 'Race Control update')}</div></article>`).join('') : '<div class="empty">No Race Control events released yet.</div>'
  }

  function driverCode(value) {
    const driver = Number(value)
    for (const frame of frames) {
      const car = frame.cars.find(candidate => Number(candidate[0]) === driver)
      if (car) return car[1]
    }
    return finite(value) ? `#${driver}` : 'unknown'
  }

  function renderStrategy(time) {
    const visible = strategies.filter(row => row.time <= time)
    const recommendation = visible.length ? visible[visible.length - 1] : null
    const state = query('.strategy-state')
    const action = query('.strategy-action')
    const detail = query('.strategy-detail')
    const plan = query('.strategy-plan')
    const reason = query('.strategy-reason')
    const actual = query('.strategy-actual')
    if (!recommendation) {
      state.textContent = data.strategy_availability || 'unavailable'
      action.textContent = 'Unavailable'
      detail.textContent = 'No strategy snapshot released at this replay time.'
      plan.innerHTML = ''
      reason.textContent = ''
      actual.textContent = ''
      actual.className = 'strategy-actual'
      return
    }
    state.textContent = recommendation.status || 'available'
    action.textContent = recommendation.action || 'Unavailable'
    const tyre = recommendation.next_compound ? ` · ${recommendation.next_compound}` : ''
    const exit = finite(recommendation.exit_position) ? `Projected exit P${Number(recommendation.exit_position)}` : 'Pit exit unavailable'
    const neighbours = [finite(recommendation.gap_ahead) ? `${Number(recommendation.gap_ahead).toFixed(1)}s behind ${driverCode(recommendation.ahead_driver)}` : null, finite(recommendation.gap_behind) ? `${Number(recommendation.gap_behind).toFixed(1)}s ahead of ${driverCode(recommendation.behind_driver)}` : null].filter(Boolean).join(' · ')
    detail.textContent = `${exit}${tyre}${neighbours ? ` · ${neighbours}` : ''}`
    plan.innerHTML = (Array.isArray(recommendation.plan) ? recommendation.plan : []).map(stint => `<span class="strategy-stint">${escapeHtml(stint.compound)} · L${escapeHtml(stint.start_lap)}-${escapeHtml(stint.end_lap)}</span>`).join('')
    reason.textContent = Array.isArray(recommendation.reasons) ? recommendation.reasons.join(' ') : ''
    const revealed = strategyEvaluations.filter(row => row.reveal <= time)
    const evaluation = revealed.length ? revealed[revealed.length - 1] : null
    if (!evaluation) {
      actual.textContent = 'Actual team decision not released yet.'
      actual.className = 'strategy-actual'
      return
    }
    const matches = Boolean(evaluation.within_two_laps) && Boolean(evaluation.compound_match)
    actual.textContent = `Actual: lap ${evaluation.actual_pit_lap} · ${evaluation.actual_compound || 'unknown'} · ${matches ? 'matched' : 'different from recommendation'}`
    actual.className = `strategy-actual ${matches ? 'match' : 'miss'}`
  }

  function significant(event) {
    const value = `${event.flag || ''} ${event.category || ''} ${event.message || ''}`.toUpperCase()
    return ['YELLOW', 'RED FLAG', 'SAFETY CAR', 'VIRTUAL SAFETY CAR', 'VSC DEPLOYED', 'VSC ENDING', 'SESSION STARTED', 'SESSION STOPPED'].some(token => value.includes(token))
  }

  function showNotification(event) {
    const notification = query('.notification')
    notification.textContent = [event.flag || event.category, event.message].filter(Boolean).join(' · ')
    notification.classList.add('visible')
    if (notificationTimer) clearTimeout(notificationTimer)
    notificationTimer = setTimeout(() => notification.classList.remove('visible'), 5000)
  }

  function announceBetween(from, to) {
    if (to <= from) return
    const crossed = events.filter(event => event.visibleTime > from && event.visibleTime <= to && significant(event))
    if (crossed.length) showNotification(crossed[crossed.length - 1])
  }

  function renderAt(time, forcePanels = false) {
    currentTime = Math.max(startTime, Math.min(endTime, time))
    const index = frameIndexAt(currentTime)
    const motionTime = reducedMotion || currentTime === endTime ? currentTime : Math.max(startTime, currentTime - frameInterval)
    const from = frameIndexAt(motionTime)
    const to = Math.min(from + 1, index)
    const span = frameTimes[to] - frameTimes[from]
    const smooth = span > 0 && span <= frameInterval
    const fraction = smooth ? (motionTime - frameTimes[from]) / span : 0
    drawCars(index, smooth ? from : index, to, fraction, currentTime)
    const second = Math.floor(currentTime / 1000)
    if (forcePanels || index !== panelFrameIndex || second !== lastPanelSecond) {
      renderSummary(frames[index], currentTime)
      renderPositions(frames[index], currentTime)
      renderWeather(currentTime)
      renderEvents(currentTime)
      if (data.focus_driver != null) renderStrategy(currentTime)
      radio.render(currentTime)
      panelFrameIndex = index
      lastPanelSecond = second
    }
    timeline.value = String(Math.round((currentTime - startTime) / 1000))
    query('.clock').textContent = formatTime(currentTime)
    archiveButton.hidden = currentTime < endTime
  }

  function tick(wallTime) {
    if (!playing) return
    if (lastWallTime == null) lastWallTime = wallTime
    const targetTime = Math.min(endTime, currentTime + (wallTime - lastWallTime) * (radio.slow() ? 1 : speed))
    const nextTime = radio.advance(currentTime, targetTime)
    lastWallTime = wallTime
    announceBetween(priorRaceTime, Math.min(nextTime, endTime))
    priorRaceTime = Math.min(nextTime, endTime)
    renderAt(nextTime)
    if (currentTime >= endTime) {
      playing = false
      playButton.textContent = '▶ Play'
      animationId = null
      return
    }
    animationId = requestAnimationFrame(tick)
  }

  playButton.onclick = () => {
    playing = !playing
    playButton.textContent = playing ? 'Ⅱ Pause' : '▶ Play'
    lastWallTime = null
    if (playing && currentTime >= endTime) {
      radio.clear()
      renderAt(startTime, true)
    }
    priorRaceTime = currentTime
    radio.togglePlayback(playing)
    if (playing && animationId == null) animationId = requestAnimationFrame(tick)
    if (!playing && animationId != null) {
      cancelAnimationFrame(animationId)
      animationId = null
    }
  }
  timeline.oninput = event => {
    radio.clear()
    playing = false
    playButton.textContent = '▶ Play'
    if (animationId != null) cancelAnimationFrame(animationId)
    animationId = null
    renderAt(startTime + Number(event.target.value) * 1000, true)
    priorRaceTime = currentTime
  }
  queryAll('.speed').forEach(button => button.onclick = () => {
    speed = Number(button.dataset.speed)
    queryAll('.speed').forEach(candidate => candidate.classList.toggle('active', candidate === button))
  })
  queryAll('.tab').forEach(button => button.onclick = () => {
    if (button.disabled) return
    view = button.dataset.view
    queryAll('.tab').forEach(candidate => candidate.classList.toggle('active', candidate === button))
    drawGeometry()
    renderAt(currentTime, true)
  })
  query('.home').onclick = () => setTriggerValue('back', Date.now())
  drawGeometry()
  renderAt(data.start_at_end ? endTime : startTime, true)
  const cleanup = () => {
    radio.clear()
    if (animationId != null) cancelAnimationFrame(animationId)
    if (notificationTimer) clearTimeout(notificationTimer)
    for (const animation of positionAnimations.values()) animation.cancel()
    positionAnimations.clear()
    positionSignals.clear()
    mounted.delete(parentElement)
  }
  mounted.set(parentElement, cleanup)
  return cleanup
}
"""

@cache
def _component():
    import streamlit as st

    return st.components.v2.component("f1_re_live", html=HTML, css=CSS, js=JS)


def render_re_live(
    payload: dict[str, Any],
    *,
    key: str,
    on_back: Callable[[], None],
    on_radio_archive: Callable[[], None],
) -> None:
    _component()(
        key=key,
        data=payload,
        height=930,
        width="stretch",
        on_back_change=on_back,
        on_radio_archive_change=on_radio_archive,
    )
