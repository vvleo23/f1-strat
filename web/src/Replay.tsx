import { useEffect, useMemo, useState } from "react";
import { Pause, Play, RotateCcw } from "lucide-react";
import { DataTable, Empty, neutral } from "./Analysis";
import type { Car, ReplayData, Session } from "./data";
import { dash, request, time } from "./data";
import { TeamMark } from "./TeamMark";

type PositionedCar = [number, number, number, ...unknown[]];
function positioned(car: Car): car is Car & PositionedCar {
  return car[1] !== null && car[2] !== null;
}

function trackColor(value?: string) {
  return value && /^#?[a-f0-9]{6}$/i.test(value) ? `#${value.replace("#", "")}` : neutral;
}

export function Replay({ session, utc }: { session?: Session; utc: boolean }) {
  const [data, setData] = useState<ReplayData>();
  const [error, setError] = useState("");
  const [cursor, setCursor] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(4);
  const [focus, setFocus] = useState<number>();
  const [view, setView] = useState("Timing");
  useEffect(() => {
    if (!session?.replay) return;
    const controller = new AbortController();
    request<ReplayData>(`replay/${session.key}`, { signal: controller.signal }, session.replayFormat === "gzip").then(setData).catch(reason => {
      if (!controller.signal.aborted) setError(reason.message);
    });
    return () => controller.abort();
  }, [session?.key, session?.replay]);
  const last = (data?.frames.length ?? 1) - 1;
  useEffect(() => {
    if (!playing || cursor >= last) return;
    const timer = window.setTimeout(() => setCursor(index => Math.min(index + 1, last)), 2000 / speed);
    return () => clearTimeout(timer);
  }, [playing, cursor, last, speed]);
  const active = playing && cursor < last;
  const frame = data?.frames[cursor];
  const drawing = useMemo(() => {
    if (!data || !frame) return null;
    const previous = data.frames.slice(0, cursor + 1);
    const traces = new Map<number, [number, number][]>();
    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    previous.forEach((snapshot, index) => {
      for (const [number, x, y] of snapshot.cars.filter(positioned)) {
        minX = Math.min(minX, x); maxX = Math.max(maxX, x);
        minY = Math.min(minY, y); maxY = Math.max(maxY, y);
        if (number === focus || (focus === undefined && index > cursor - 240)) {
          const points = traces.get(number) ?? [];
          points.push([x, -y]);
          traces.set(number, points);
        }
      }
    });
    if (!Number.isFinite(minX)) return null;
    const padding = Math.max(maxX - minX, maxY - minY, 500) * 0.1;
    return {
      traces, viewBox: `${minX - padding} ${-maxY - padding} ${maxX - minX + 2 * padding} ${maxY - minY + 2 * padding}`,
      radius: padding / 17,
    };
  }, [cursor, data, focus, frame]);
  if (!session?.replay) return <Empty text="Select a session with available replay data from the schedule." />;
  if (!data || !frame) return <Empty text={error || "Loading recorded session…"} />;
  const drivers = new Map(data.drivers.map(row => [row.driver_number, row]));
  const current = Date.parse(frame.time);
  const events = <T extends { release: string }>(rows: T[]) => rows.filter(row => Date.parse(row.release) <= current);
  const messages = events(data.events.race_control);
  const condition = events(data.events.weather).at(-1);
  const forecast = events(data.events.forecast).filter(row => {
    const age = current - Date.parse(row.valid_time);
    return age >= 0 && age < 3_600_000;
  }).at(-1);
  const pits = events(data.events.pit);
  const stints = events(data.events.stints);
  const cars = [...frame.cars].sort((a, b) => (a[3] ?? Infinity) - (b[3] ?? Infinity));
  const laps = cars.flatMap(car => car[4] ?? []);
  const lap = laps.length ? Math.max(...laps) : null;
  const driverLabel = (number: number) => drivers.get(number)?.name_acronym ?? `#${number}`;
  const driverWithTeam = (number: number) => {
    const driver = drivers.get(number);
    const team = session.roster[number]?.team_name;
    const paint = trackColor(driver?.team_colour);
    return <span className="competitor">{team ? <TeamMark name={team} color={paint} /> : <i style={{ background: paint }} />}
      {driverLabel(number)}</span>;
  };
  const stamp = new Intl.DateTimeFormat("en-GB", {
    hour: "2-digit", minute: "2-digit", second: "2-digit", timeZone: utc ? "UTC" : undefined,
  }).format(new Date(frame.time));
  return <>
    <div className="view-toolbar">
      <span className="toolbar-note">{session.name} · {time(session.start, utc)} · {data.status}</span>
      <label>Driver<select value={focus ?? ""} onChange={event => setFocus(event.target.value ? Number(event.target.value) : undefined)}>
        <option value="">All drivers</option>{data.drivers.map(driver => <option key={driver.driver_number} value={driver.driver_number}>
          {driver.full_name ?? driverLabel(driver.driver_number)}
        </option>)}
      </select></label>
      <span className="toolbar-note">{lap !== null ? `Lap ${lap}` : "Opening coverage"} · {stamp}</span>
    </div>
    <div className="replay-grid">
      <div className="track">
        {drawing ? <svg viewBox={drawing.viewBox} role="img" aria-label="Recorded car locations">
          {[...drawing.traces].map(([number, points]) => <polyline key={number} points={points.map(point => point.join(",")).join(" ")}
            fill="none" stroke={focus === number ? trackColor(drivers.get(number)?.team_colour) : "#647988"}
            strokeLinecap="round" strokeLinejoin="round" strokeWidth={focus === number ? "2" : ".8"} vectorEffect="non-scaling-stroke" opacity={focus === number ? .65 : .26} />)}
          {frame.cars.filter(positioned).map(([number, x, y]) => <circle key={number} cx={x} cy={-y} r={drawing.radius * (focus === number ? 1.6 : 1)}
            fill={trackColor(drivers.get(number)?.team_colour)} stroke="#f1f1f5" strokeWidth={1} vectorEffect="non-scaling-stroke"><title>{driverLabel(number)}</title></circle>)}
        </svg> : <Empty text="Car positions are unavailable at this time." />}
        <div className="track-status"><b>{messages.filter(row => row.flag).at(-1)?.flag ?? "Track status unavailable"}</b>
          {condition && <span>Observed air {condition.air_temperature ?? dash} °C · Track {condition.track_temperature ?? dash} °C</span>}
          {forecast && <span>Open-Meteo forecast {forecast.temperature_2m ?? dash} °C · {forecast.precipitation ?? dash} mm</span>}</div>
      </div>
      <div className="replay-details">
        <div className="segments">{["Timing", "Race control", "Pit stops"].map(tab =>
          <button key={tab} aria-pressed={tab === view} onClick={() => setView(tab)}>{tab}</button>)}</div>
        {view === "Timing" && <DataTable empty="No timing observations have been released." rows={cars.filter(car => car[3] !== null || car[4] !== null).map(car => ({
          key: car[0], cells: [
            { label: "Pos", value: car[3] }, { label: "Driver", value: driverWithTeam(car[0]) },
            { label: "Gap", value: car[5] }, { label: "Tyre", value: stints.findLast(row => row.driver_number === car[0])?.compound },
          ],
        }))} />}
        {view === "Race control" && <DataTable empty="No messages have been released." rows={[...messages].reverse().map((row, index) => ({
          key: `${row.release}:${index}`, cells: [{ label: "Released", value: time(row.release, utc) },
            { label: "Message", value: <span title={row.message ?? undefined}>{row.message}</span> }],
        }))} />}
        {view === "Pit stops" && <DataTable empty="No pit stops have been released." rows={[...pits].reverse().map((row, index) => ({
          key: `${row.release}:${index}`, cells: [{ label: "Driver", value: driverWithTeam(row.driver_number) },
            { label: "Lap", value: row.lap_number }, { label: "Stop", value: row.stop_duration_seconds == null ? dash : `${row.stop_duration_seconds.toFixed(2)} s` }],
        }))} />}
      </div>
    </div>
    <div className="replay-controls">
      <button className="icon-button" onClick={() => { setCursor(0); setPlaying(false); }} aria-label="Restart"><RotateCcw size={17} /></button>
      <button className="primary icon-button" onClick={() => {
        if (cursor >= last) setCursor(0);
        setPlaying(!active);
      }} aria-label={active ? "Pause" : "Play"}>{active ? <Pause size={17} /> : <Play size={17} />}</button>
      <input type="range" min="0" max={last} value={cursor} aria-label="Replay time" aria-valuetext={stamp}
        onChange={event => setCursor(Number(event.target.value))} />
      <select aria-label="Playback speed" value={speed} onChange={event => setSpeed(Number(event.target.value))}>
        {[1, 2, 4, 8, 16].map(value => <option key={value} value={value}>{value}×</option>)}
      </select>
    </div>
  </>;
}
