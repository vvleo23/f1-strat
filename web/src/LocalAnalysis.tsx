import { useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { DataTable, Empty } from "./Analysis";
import { TeamMark, TeamName } from "./TeamMark";
import type { Meeting, Season, Session } from "./data";
import { dash, day, local, request, sessionName, time } from "./data";
import { scoreF15, type F15ScoringRows } from "./f15";

type Value = string | number | null;
type RecordRow = Record<string, Value>;
const makeCells = (values: Record<string, ReactNode>) => Object.entries(values).map(([label, value]) => ({ label, value }));
const number = (value: Value | undefined, digits = 1) => typeof value === "number" ? value.toFixed(digits) : dash;
const percent = (value: Value | undefined) => typeof value === "number" ? Math.round(value * 100) + "%" : dash;

function useLocal<T>(path: string | null, revision = 0, poll = 0) {
  const [data, setData] = useState<T>();
  const [error, setError] = useState("");
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    let timer: number | undefined;
    const load = async () => {
      try {
        const result = await request<T>(path, { signal: controller.signal });
        if (!controller.signal.aborted) { setData(result); setError(""); }
      } catch (reason) {
        if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : "The data is unavailable.");
      }
      if (poll && !controller.signal.aborted) timer = window.setTimeout(load, poll);
    };
    void load();
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [path, revision, poll]);
  return { data, error };
}

export function Weather({ season, meeting, utc, revision }: {
  season: number; meeting?: Meeting; utc: boolean; revision: number;
}) {
  const { data, error } = useLocal<{ rows: { session: string; start: string | null; forecast: RecordRow | null; observed: RecordRow | null }[] }>(
    meeting ? `weather/${season}/${meeting.key}` : null, revision,
  );
  return <>
    <div className="view-toolbar"><strong>{meeting?.name}</strong><span className="toolbar-note">
      {utc ? "UTC" : "Local time"} · Observations by <a href="https://openf1.org/">OpenF1</a> · Forecasts by <a href="https://open-meteo.com/">Open-Meteo</a> (<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>, interpolated where needed)
    </span></div>
    {!local && data?.rows.some(row => !row.forecast) && <span className="toolbar-note">Forecasts require a documented publication time.</span>}
    <DataTable empty={error || (data ? "No session schedule is available." : "Reading weather snapshots…")} rows={(data?.rows ?? []).map((row, index) => ({
      key: index, cells: makeCells({
        Session: sessionName(row.session), Start: time(row.start, utc),
        Observed: typeof row.observed?.event_time === "string" ? time(row.observed.event_time, utc) : dash,
        "Observed air °C": number(row.observed?.air_temperature), "Observed track °C": number(row.observed?.track_temperature),
        "Forecast air °C": number(row.forecast?.temperature), "Forecast rain mm": number(row.forecast?.rain),
        "Forecast wind m/s": number(row.forecast?.wind_speed_ms),
      }),
    }))} />
  </>;
}

type PredictionData = { rows: RecordRow[]; metrics: RecordRow[]; decisionTime?: string; status: string; reasons?: string[] };

export function Prediction({ session, teamColors, busy, onCalculate, revision, showcase = false, compact = false }: {
  session?: Session; teamColors: Season["teams"]; busy?: boolean; onCalculate?: () => void; revision: number; showcase?: boolean; compact?: boolean;
}) {
  const { data, error } = useLocal<PredictionData>(
    session && (local || showcase || session.prediction) ? `prediction/${session.key}` : null, revision,
  );
  const [mode, setMode] = useState("Grid comparison");
  const [focus, setFocus] = useState("");
  const actual = new Map(session?.results.map(row => [row.driver_number, row.position]));
  const rows: RecordRow[] = (data?.rows ?? []).map(row => {
    if (local || showcase) return row;
    const position = actual.get(Number(row.driver_number)) ?? null;
    return {
      ...row, actual_position: position,
      baseline_position_error: position !== null && typeof row.baseline_position === "number" ? Math.abs(position - row.baseline_position) : null,
      complex_position_error: position !== null && typeof row.predicted_position === "number" ? Math.abs(position - row.predicted_position) : null,
    };
  });
  rows.sort((a, b) => Number(a.predicted_position ?? Infinity) - Number(b.predicted_position ?? Infinity));
  const selected = rows.find(row => String(row.driver_number) === focus) ?? rows[0];
  const teamOf = (row: RecordRow) => typeof row.team_name === "string" && row.team_name
    ? row.team_name : session?.roster[Number(row.driver_number)]?.team_name;
  const teamLabel = (row: RecordRow) => {
    const team = teamOf(row);
    return team ? <TeamName name={team} color={teamColors[team]} /> : null;
  };
  const markedDriver = (row: RecordRow) => {
    const team = teamOf(row);
    return <span className="competitor">{team && <TeamMark name={team} color={teamColors[team]} />}
      {row.name_acronym ?? row.driver_number}</span>;
  };
  return <>
    <div className="view-toolbar">
      {local ? <button className="primary" disabled={!session?.start || session.status === "cancelled" || busy} onClick={onCalculate}>Calculate qualifying prediction</button>
        : <span className="toolbar-note">{showcase ? "Historical prediction" : "Pre-qualifying prediction"}</span>}
      {data && <span className={`status ${data.status === "partial" ? "highlight" : ""}`}>{data.status}</span>}
      {data?.decisionTime && <span className="toolbar-note">Decision time · {day(data.decisionTime, true)} · {time(data.decisionTime, true)} UTC</span>}
    </div>
    {compact && <div className="weekend-table"><DataTable empty={error || "Prediction is unavailable."}
      rows={rows.map(row => ({ key: String(row.driver_number), cells: makeCells({
        Driver: markedDriver(row), Prediction: row.predicted_position ?? dash,
        Actual: row.actual_position ?? dash, Error: row.complex_position_error ?? dash,
      }) }))} /></div>}
    {!compact && <>
    {data?.reasons?.length ? <span className="toolbar-note" title={data.reasons.join(" ")}>{data.reasons[0]}</span> : null}
    {!!data?.metrics.length && <div className="metrics-strip">{data.metrics.map(row => <div key={row.model}>
      <strong>{row.model}</strong><span>Mean position error <b>{number(row.position_mae, 2)}</b></span>
      <span>Rank correlation <b>{number(row.spearman, 2)}</b></span><span>Top five overlap <b>{percent(row.top_5_overlap)}</b></span>
    </div>)}</div>}
    {rows.length ? <>
      <div className="view-toolbar"><div className="segments">{["Grid comparison", "Driver focus", "Technical details"].map(item =>
        <button key={item} aria-pressed={mode === item} onClick={() => setMode(item)}>{item}</button>)}</div>
        {mode === "Driver focus" && <label>Driver<select value={String(selected?.driver_number ?? "")} onChange={event => setFocus(event.target.value)}>
          {rows.map(row => <option value={String(row.driver_number)} key={row.driver_number}>{row.name_acronym}</option>)}
        </select></label>}
      </div>
      {mode === "Driver focus" && selected ? <div className="metrics-strip"><div>
        <strong>{selected.name_acronym}</strong>{teamLabel(selected)}<span>Actual <b>{selected.actual_position ?? dash}</b></span>
        <span>Baseline <b>{selected.baseline_position ?? dash}</b></span><span>Prediction <b>{selected.predicted_position ?? dash}</b></span>
      </div><div><span>Top 15 <b>{percent(selected.top_15_probability)}</b></span><span>Top 10 <b>{percent(selected.top_10_probability)}</b></span>
        <span>Top 5 <b>{percent(selected.top_5_probability)}</b></span></div></div> :
      <DataTable key={mode} empty="No qualifying prediction rows are available." rows={rows.map(row => ({
        key: String(row.driver_number), cells: makeCells(mode === "Grid comparison" ? {
          Driver: row.name_acronym, Team: teamLabel(row), Actual: row.actual_position, Baseline: row.baseline_position,
          Prediction: row.predicted_position, "Baseline error": row.baseline_position_error,
          "Prediction error": row.complex_position_error, Closer: row.closer_model,
        } : {
          Driver: markedDriver(row), "Baseline (s)": number(row.baseline_lap_seconds, 3), "Predicted (s)": number(row.projected_lap_seconds, 3),
          "Gap (s)": number(row.projected_gap_seconds, 3), "Top 15": percent(row.top_15_probability),
          "Top 10": percent(row.top_10_probability), "Top 5": percent(row.top_5_probability), Sessions: row.evidence_count, Status: row.row_status,
        }),
      }))} />}
    </> : <Empty text={error || (!session ? "Select a qualifying session." : data || (!local && !session.prediction && !showcase)
      ? "No qualifying prediction has been saved for this session." : "Reading prediction snapshot…")} />}
    </>}
  </>;
}

type F15Data = {
  teams: string[]; excluded: string[]; drivers: { driver_number: number; full_name: string }[];
  sessions: { session_id: string; meeting_id: string; session_name: string; session_kind: string; data_status: string }[];
  results: RecordRow[]; driverStandings: RecordRow[]; constructorStandings: RecordRow[];
  scoringResults?: F15ScoringRows; pointsBySession?: Record<string, number[]>;
};

export function F15({ season }: { season: Season }) {
  const [teams, setTeams] = useState<string[]>();
  const [drivers, setDrivers] = useState<string[]>([]);
  const [view, setView] = useState("Drivers");
  const [session, setSession] = useState("");
  const [query, setQuery] = useState("");
  const filter = useRef<HTMLDialogElement>(null);
  const params = new URLSearchParams();
  if (teams !== undefined) params.set("custom", "1");
  teams?.forEach(team => params.append("team", team));
  drivers.forEach(driver => params.append("driver", driver));
  const { data, error } = useLocal<F15Data>(`f1-5/${season.season}${local ? `?${params}` : ""}`);
  const selectedTeams = teams ?? data?.excluded;
  const scored = useMemo(() => !local && data?.scoringResults && data.pointsBySession
    ? scoreF15(data.scoringResults, data.pointsBySession, selectedTeams ?? [], drivers) : data,
  [data, selectedTeams, drivers]);
  if (!data || !scored || !selectedTeams) return <Empty text={error || "Loading F1.5 results…"} />;
  const chosen = session || data.sessions.findLast(item => item.data_status !== "unavailable")?.session_id;
  const byName = new Map(data.drivers.map(row => [row.driver_number, row.full_name]));
  const rows: RecordRow[] = view === "Session" ? scored.results.filter(row => row.session_id === chosen) :
    view === "Drivers" ? scored.driverStandings : scored.constructorStandings;
  const toggle = (values: string[], entry: string) => values.includes(entry) ? values.filter(value => value !== entry) : [...values, entry];
  const covered = data.sessions.filter(item => item.data_status !== "unavailable");
  return <>
    <div className="view-toolbar">
      <div className="segments">{["Drivers", "Constructors", "Session"].map(mode =>
        <button key={mode} aria-pressed={mode === view} onClick={() => setView(mode)}>{mode}</button>)}</div>
      <button className="selection-control" onClick={() => filter.current?.showModal()}>Edit eligible teams and drivers</button>
    </div>
    <dialog ref={filter} className="f15-filter" aria-labelledby="f15-filter-title">
      <div className="f15-filter-header"><h2 id="f15-filter-title">F1.5 eligibility</h2>
        <input className="table-search" aria-label="Find team or driver" placeholder="Find team or driver" type="search"
          value={query} onChange={event => setQuery(event.target.value)} />
      </div>
      <div className="f15-filter-list">
        <fieldset><legend>Teams</legend>{data.teams.filter(team => team.toLowerCase().includes(query.trim().toLowerCase())).map(team => {
          const included = !selectedTeams.includes(team);
          return <label className="f15-option" key={team}>
            <input type="checkbox" checked={included} onChange={() => setTeams(toggle(selectedTeams, team))} />
            <TeamName name={team} color={season.teams[team]} /><small aria-hidden="true">{included ? "Included" : "Excluded"}</small>
          </label>;
        })}</fieldset>
        <fieldset><legend>Drivers</legend>{data.drivers.filter(driver =>
          `${driver.full_name} ${driver.driver_number}`.toLowerCase().includes(query.trim().toLowerCase())).map(driver => {
          const id = String(driver.driver_number);
          const included = !drivers.includes(id);
          return <label className="f15-option" key={id}>
            <input type="checkbox" checked={included} onChange={() => { setTeams(selectedTeams); setDrivers(toggle(drivers, id)); }} />
            <span>{driver.full_name}</span><small aria-hidden="true">{included ? "Included" : "Excluded"}</small>
          </label>;
        })}</fieldset>
      </div>
      <span className="toolbar-note">A team exclusion applies to results scored for that team.</span>
      <div className="f15-filter-actions"><button onClick={() => { setTeams(undefined); setDrivers([]); }}>Reset exclusions</button>
        <button className="primary" onClick={() => filter.current?.close()}>Done</button></div>
    </dialog>
    <span className="toolbar-note">{covered.length}/{data.sessions.length} sessions · {selectedTeams.length} teams excluded · {drivers.length} drivers excluded
      {error && " · " + error}</span>
    {view === "Session" && <div className="view-toolbar"><label>Session<select value={chosen ?? ""} onChange={event => setSession(event.target.value)}>
      {data.sessions.map(item => <option key={item.session_id} value={item.session_id}>
        {season.meetings.find(meeting => meeting.id === item.meeting_id)?.name ?? item.meeting_id} · {item.session_name}
      </option>)}
    </select></label></div>}
    <DataTable key={view + (chosen ?? "")} empty="No eligible local results are available under these exclusions." rows={rows.map(row => {
      const team = typeof row.team_name === "string" && row.team_name
        ? <TeamName name={row.team_name} color={season.teams[row.team_name]} /> : null;
      return {
        key: String(row.driver_number ?? row.team_name), cells: makeCells(view === "Session" ? {
          Driver: row.full_name, Team: team, Official: row.position, "F1.5 position": row.f1_5_position,
          Status: row.result_status, Points: row.f1_5_points,
        } : {
          Rank: row.rank, [view === "Drivers" ? "Driver" : "Constructor"]: view === "Drivers" ? byName.get(Number(row.driver_number)) ?? row.driver_number : team,
          Points: row.f1_5_points,
        }),
      };
    })} />
  </>;
}

export function Activity({ season, utc }: { season: number; utc: boolean }) {
  const { data, error } = useLocal<{
    activity: RecordRow[]; coverage: RecordRow[]; bytesOnDisk: number; activeRows: number;
    progress: Record<string, { name: string; status: string; events: RecordRow[] }>;
  }>(
    `activity/${season}`, 0, local ? 2500 : 0,
  );
  const [view, setView] = useState(local ? "Live jobs" : "All activity");
  const [filter, setFilter] = useState("All");
  const [job, setJob] = useState("");
  const progress = Object.entries(data?.progress ?? {});
  const current = progress.find(([id]) => id === job) ?? progress[0];
  const activity = data?.activity.filter(row => filter === "All" || row.status === filter) ?? [];
  const rows = view === "Live jobs" ? [...current?.[1].events ?? []].reverse() : view === "Season coverage" ? data?.coverage ?? [] : activity;
  const active = progress.filter(([, entry]) => entry.status === "running").length;
  return <>
    <div className="view-toolbar">
      <div className="segments">{(local ? ["Live jobs", "Season coverage", "Timeline", "All activity"] : ["Timeline", "All activity"]).map(item =>
        <button key={item} aria-pressed={view === item} onClick={() => setView(item)}>{item}</button>)}</div>
      {view === "Live jobs" && current && <label>Job<select value={current[0]} onChange={event => setJob(event.target.value)}>
        {progress.map(([id, value]) => <option key={id} value={id}>{value.name} · {value.status}</option>)}
      </select></label>}
      {(view === "Timeline" || view === "All activity") && <label>Status<select value={filter} onChange={event => setFilter(event.target.value)}>
        <option>All</option>{[...new Set(data?.activity.map(row => String(row.status)))].sort().map(item => <option key={item}>{item}</option>)}
      </select></label>}
      {error && <span className="toolbar-note">{error}</span>}
    </div>
    {view === "Live jobs" && data && <div className="metrics-strip"><div>
      <span>Running <b>{active}</b></span><span>Stalled <b>{progress.length - active}</b></span>
      <span>Rows loaded <b>{data.activeRows.toLocaleString("en-GB")}</b></span>
      <span>Data on disk <b>{(data.bytesOnDisk / 1_073_741_824).toFixed(2)} GiB</b></span>
      {data.activity[0] && <span>Last activity <b>{time(String(data.activity[0].time), utc)}</b></span>}
    </div></div>}
    {view === "Timeline" ? <ActivityTimeline activity={activity} utc={utc} /> :
    <DataTable key={view} empty={error || (data ? "No pipeline entries match this view." : "Loading pipeline activity…")} rows={rows.map((row, index) => ({
      key: index, cells: makeCells(view === "Live jobs" ? {
        Updated: time(typeof row.recorded_at === "string" ? row.recorded_at : null, utc), Session: row.session_key,
        Endpoint: row.endpoint ?? row.stage, Status: row.status, Rows: row.row_count,
      } : view === "Season coverage" ? {
        Weekend: row.weekend, Overall: row.overall, Sessions: row.sessions_ok + "/" + row.sessions_total, OpenF1: row.openf1_weekend_facts,
        Wikidata: row.wikidata, Weather: row.open_meteo, Geometry: row.track_geometry,
      } : {
        Date: day(String(row.time), utc), Time: time(String(row.time), utc), Type: row.kind, Activity: row.name, Status: row.status,
      }),
    }))} />}
  </>;
}

function ActivityTimeline({ activity, utc }: { activity: RecordRow[]; utc: boolean }) {
  const entries = activity.map(row => ({ row, date: Date.parse(String(row.time)) })).filter(entry => Number.isFinite(entry.date));
  if (!entries.length) return <Empty text="No pipeline activity is available for this filter." />;
  const kinds = [...new Set(entries.map(({ row }) => row.kind))];
  const start = Math.min(...entries.map(row => row.date));
  const end = Math.max(...entries.map(row => row.date));
  const span = Math.max(1, end - start);
  const y = (index: number) => 38 + (index + 0.5) * 255 / kinds.length;
  const colors: Record<string, string> = { available: "#63d7aa", stale: "#9dbaae", partial: "#f3cb68", running: "#6bb7f1", unavailable: "#f26a72" };
  return <div className="progression">
    <svg viewBox="0 0 850 345" role="img" aria-label="Pipeline activity timeline">
      {kinds.map((kind, index) => <g key={String(kind)}>
        <text x="12" y={y(index) + 4}>{kind}</text>
        <line x1="136" x2="818" y1={y(index)} y2={y(index)} />
      </g>)}
      {entries.map(({ row, date }, index) => <circle key={index} cx={136 + 682 * (date - start) / span} cy={y(kinds.indexOf(row.kind))}
        r="4" fill={colors[String(row.status)] ?? "#aab2c3"}>
        <title>{row.name} · {row.status} · {day(String(row.time), utc)} {time(String(row.time), utc)}</title>
      </circle>)}
      <text x="136" y="320">{day(new Date(start).toISOString(), utc)}</text>
      <text x="818" y="320" textAnchor="end">{day(new Date(end).toISOString(), utc)}</text>
    </svg>
    <span>Jobs and snapshot updates · {utc ? "UTC" : "Local time"}</span>
  </div>;
}
