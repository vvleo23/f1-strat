import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { ChevronLeft, ChevronRight, Flag, BarChart3 } from "lucide-react";
import { dash, local, request, sessionName, time } from "./data";
import type { FinalRange, Meeting, Season, Session, Standing } from "./data";
import { qualifyingToFinish, summarizeQualifyingToFinish } from "./qualifyingToFinish";

type Column = { label: string; value: ReactNode };
type Row = { key: string | number; cells: Column[] };
type DriverProps = { data: Season; number: number; session?: Session };
export const neutral = "#8895a4";

export function DriverName({ data, number, session }: DriverProps) {
  const driver = session?.roster[number] ?? data.drivers[number];
  return <span className="competitor"><i style={{ backgroundColor: data.teams[driver?.team_name ?? ""] ?? neutral }} />
    {driver?.full_name ?? `#${number}`}</span>;
}

function TeamName({ data, name }: { data: Season; name: string }) {
  return <span className="competitor"><i style={{ backgroundColor: data.teams[name] ?? neutral }} />{name}</span>;
}

export function Empty({ text }: { text: string }) {
  return <div className="empty"><BarChart3 size={22} aria-hidden="true" /><p>{text}</p></div>;
}

export function Pages({ count, size, page, setPage }: {
  count: number; size: number; page: number; setPage: (page: number) => void;
}) {
  const total = Math.max(1, Math.ceil(count / size));
  return <div className="pagination">
    <span>{count > 0 ? `${page * size + 1}–${Math.min(count, (page + 1) * size)} of ${count}` : "0 entries"}</span>
    <div><button className="icon-button" disabled={page === 0} onClick={() => setPage(page - 1)} aria-label="Previous page"><ChevronLeft size={17} /></button>
      <button className="icon-button" disabled={page + 1 >= total} onClick={() => setPage(page + 1)} aria-label="Next page"><ChevronRight size={17} /></button></div>
  </div>;
}

export function DataTable({ rows, empty, wide = false }: { rows: Row[]; empty: string; wide?: boolean }) {
  const viewport = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState(8);
  const [page, setPage] = useState(0);
  useEffect(() => {
    if (!viewport.current) return;
    const observer = new ResizeObserver(([entry]) => setSize(Math.max(1, Math.floor((entry.contentRect.height - 37) / 39))));
    observer.observe(viewport.current);
    return () => observer.disconnect();
  }, []);
  const current = Math.min(page, Math.max(0, Math.ceil(rows.length / size) - 1));
  return <div className="data-table">
    <div ref={viewport} className={wide ? "table-viewport wide-table" : "table-viewport"}>
      {rows.length ? <table>
        <thead><tr>{rows[0].cells.map(cell => <th key={cell.label} scope="col">{cell.label}</th>)}</tr></thead>
        <tbody>{rows.slice(current * size, (current + 1) * size).map(row =>
          <tr key={row.key}>{row.cells.map(cell => <td key={cell.label}>{cell.value ?? dash}</td>)}</tr>)}</tbody>
      </table> : <Empty text={empty} />}
    </div>
    <Pages count={rows.length} size={size} page={current} setPage={setPage} />
  </div>;
}

const cells = (values: Record<string, ReactNode>) => Object.entries(values).map(([label, value]) => ({ label, value }));

export function Results({ data, meeting, session, utc, onMeeting, onSession }: {
  data: Season; meeting?: Meeting; session?: Session; utc: boolean;
  onMeeting: (meeting: Meeting) => void; onSession: (session: Session) => void;
}) {
  const qualifying = /qualif|shootout/i.test(session?.name ?? "");
  const grid = new Map(session?.grid?.map(row => [row.driver_number, row.grid_position]));
  const withGrid = grid.size > 0;
  const qualiRanks = new Map(meeting?.sessions.find(row => row.name.toLowerCase() === "qualifying")
    ?.results.map(row => [row.driver_number, row.position]));
  const withQuali = !withGrid && session?.name === "Race" && qualiRanks.size > 0;
  const rows = [...session?.results ?? []].sort((a, b) => (a.position ?? Infinity) - (b.position ?? Infinity)).map(row => ({
    key: row.driver_number,
    cells: cells({
      Position: row.position,
      Driver: <DriverName data={data} number={row.driver_number} session={session} />,
      Team: (session?.roster[row.driver_number] ?? data.drivers[row.driver_number])?.team_name,
      ...(withGrid ? { Grid: grid.get(row.driver_number), Change: positionChange(grid.get(row.driver_number), row.position, row.dns || row.dsq) } : {}),
      ...(withQuali ? { Qualifying: qualiRanks.get(row.driver_number), Change: positionChange(qualiRanks.get(row.driver_number), row.position, row.dns || row.dsq) } : {}),
      [qualifying ? "Time" : "Time / gap"]: qualifying
        ? formatQualifying(row.duration_raw)
        : row.gap_to_leader_raw ?? row.duration_raw,
      ...(qualifying ? {} : { Points: row.points }),
      Status: row.dsq ? "DSQ" : row.dns ? "DNS" : row.dnf ? "DNF" : dash,
    }),
  }));
  return <>
    <div className="view-toolbar">
      <label>Weekend<select value={meeting?.key ?? ""} onChange={event => {
        const choice = data.meetings.find(row => row.key === Number(event.target.value));
        if (choice) onMeeting(choice);
      }}>{data.meetings.map(row => <option key={row.key} value={row.key}>{row.name}</option>)}</select></label>
      <label>Session<select value={session?.key ?? ""} onChange={event => {
        const choice = meeting?.sessions.find(row => row.key === Number(event.target.value));
        if (choice) onSession(choice);
      }}>{meeting?.sessions.map(row => <option key={row.key} value={row.key}>{sessionName(row.name)}</option>)}</select></label>
      {session && <span className="toolbar-note"><Flag size={14} /> {time(session.start, utc)} · {session.dataStatus}</span>}
    </div>
    <DataTable key={session?.key} rows={rows} empty="Results are unavailable for this session." />
  </>;
}

function positionChange(grid: number | null | undefined, finish: number | null, excluded: boolean | null) {
  if (!grid || !finish || excluded) return null;
  const change = grid - finish;
  return change > 0 ? "+" + change : String(change);
}

function formatQualifying(raw: string | null) {
  if (!raw) return dash;
  try {
    const parsed: unknown = JSON.parse(raw);
    const values = Array.isArray(parsed) ? parsed : [parsed];
    const present = values.filter((value): value is number => typeof value === "number" && Number.isFinite(value) && value > 0);
    const last = present.at(-1);
    if (last == null) return dash;
    const millis = Math.round(last * 1000);
    return `${Math.floor(millis / 60000)}:${((millis % 60000) / 1000).toFixed(3).padStart(6, "0")}`;
  } catch {
    return dash;
  }
}

function Segments<T extends string>({ values, value, setValue }: {
  values: T[]; value: T; setValue: (value: T) => void;
}) {
  return <div className="segments">{values.map(item => <button key={item} aria-pressed={item === value} onClick={() => setValue(item)}>{item}</button>)}</div>;
}

function standingName(data: Season, row: Standing) {
  return row.driver_number === undefined ? row.team_name ?? dash : data.drivers[row.driver_number]?.full_name ?? `#${row.driver_number}`;
}

export function Standings({ data, drivers }: { data: Season; drivers: boolean }) {
  const [tab, setTab] = useState("Standings");
  const payload = drivers ? data.driverStandings : data.constructorStandings;
  const ranges = drivers ? data.ranges : data.constructorRanges ?? [];
  const missing = drivers ? data.rangeMissing : data.constructorRangeMissing ?? [];
  const rows = [...payload.rows].sort((a, b) => a.position_current - b.position_current);
  const eligible = data.meetings.flatMap(meeting => meeting.sessions.map(session => ({ session, meeting })));
  const source = eligible.find(row => row.session.id === rows[0]?.session_id);
  return <>
    <div className="view-toolbar"><Segments values={["Standings", "Progression", "Final ranges"]}
      value={tab} setValue={setTab} />
      {source && tab === "Standings" && <span className="toolbar-note">After {source.meeting.name} · {source.session.name}</span>}
      {tab === "Final ranges" && missing.length > 0 &&
        <span className="toolbar-note warning">{missing.length} scoring sessions missing from the snapshot</span>}
    </div>
    {tab === "Standings" && <DataTable rows={rows.map(row => ({
      key: row.driver_number ?? row.team_name ?? row.position_current,
      cells: cells({ Position: row.position_current,
        [drivers ? "Driver" : "Constructor"]: row.driver_number === undefined
          ? <TeamName data={data} name={standingName(data, row)} />
          : <DriverName data={data} number={row.driver_number} />,
        ...(drivers ? { Team: data.drivers[row.driver_number ?? -1]?.team_name } : {}),
        Points: <strong>{row.points_current ?? dash}</strong>,
      }),
    }))} empty="No verified standings snapshot is available." />}
    {tab === "Progression" && <Progression data={data} history={payload.history} />}
    {tab === "Final ranges" && <Ranges data={data} ranges={ranges} />}
  </>;
}

function Progression({ data, history }: { data: Season; history: Standing[] }) {
  if (!history.length) return <Empty text="No standings progression is available." />;
  const rounds = new Map(data.meetings.flatMap(meeting => meeting.sessions.map(session => [session.id, meeting.round] as const)));
  const yMax = Math.max(2, ...history.map(row => row.position_current));
  const xMax = Math.max(2, ...data.meetings.map(meeting => meeting.round ?? 0));
  const series = Map.groupBy(history, row => row.driver_number ?? row.team_name ?? "");
  return <div className="progression">
    <svg viewBox="0 0 850 365" role="img" aria-label="Championship position by round">
      {Array.from({ length: yMax }, (_, i) => <g key={i}>
        <line x1="42" x2="822" y1={28 + i * 292 / (yMax - 1)} y2={28 + i * 292 / (yMax - 1)} />
        {(i === 0 || (i + 1) % (yMax > 12 ? 5 : 2) === 0 || i === yMax - 1) && <text x="15" y={32 + i * 292 / (yMax - 1)}>P{i + 1}</text>}
      </g>)}
      {Array.from({ length: xMax }, (_, i) => <text key={i} x={42 + i * 780 / (xMax - 1)} y="345" textAnchor="middle">{i + 1}</text>)}
      {[...series].map(([key, values]) => {
        const team = typeof key === "number" ? data.drivers[key]?.team_name : key;
        const color = data.teams[team ?? ""] ?? neutral;
        const points = values.flatMap(row => {
          const round = rounds.get(row.session_id);
          return round ? [[42 + (round - 1) * 780 / (xMax - 1), 28 + (row.position_current - 1) * 292 / (yMax - 1), round, row.position_current]] : [];
        }).sort((a, b) => a[2] - b[2]);
        return <g key={key} style={{ color }}>
          {points.slice(1).map((point, index) => point[2] === points[index][2] + 1 && <path key={index}
            d={`M${points[index][0]} ${points[index][1]}L${point[0]} ${point[1]}`} stroke="currentColor" fill="none" />)}
          {points.map(([x, y, round, position]) => <circle key={round} cx={x} cy={y} r="3.7" fill="currentColor">
            <title>{standingName(data, values[0])} · Round {round} · P{position}</title></circle>)}
        </g>;
      })}
    </svg>
    <span>Round · Rank after each recorded Grand Prix</span>
  </div>;
}

function Ranges({ data, ranges }: { data: Season; ranges: FinalRange[] }) {
  const max = Math.max(2, ...ranges.map(row => row.worst_position));
  const percent = (position: number) => (position - 1) * 100 / (max - 1);
  return <DataTable rows={ranges.map(row => {
    const identity = "driver_number" in row
      ? { key: row.driver_number, team: data.drivers[row.driver_number]?.team_name, cells: { Driver: <DriverName data={data} number={row.driver_number} /> } }
      : { key: row.team_name, team: row.team_name, cells: { Constructor: <TeamName data={data} name={row.team_name} /> } };
    return {
      key: identity.key, cells: cells({
        ...identity.cells,
        Current: row.position_current,
        "Possible finish": <div className="rank-track" role="img" aria-label={`P${row.best_position} to P${row.worst_position}, current P${row.position_current}`}>
          <i style={{ left: `${percent(row.best_position)}%`, width: `${percent(row.worst_position) - percent(row.best_position)}%`,
            color: data.teams[identity.team ?? ""] ?? neutral }} />
          <b style={{ left: `${percent(row.position_current)}%` }} />
        </div>,
        Range: row.best_position === row.worst_position ? `P${row.best_position} · Locked` : `P${row.best_position}–P${row.worst_position}`,
      }),
    };
  })} empty="A verified scoring calendar and standings snapshot are required." />;
}

export function DriverStats({ data }: { data: Season }) {
  const [view, setView] = useState("Overview");
  const [direction, setDirection] = useState("Gained");
  const tabs = <Segments values={["Overview", "Grid to finish", "Qualifying to finish"]} value={view} setValue={setView} />;
  if (view === "Qualifying to finish") {
    return <QualifyingToFinish key={data.season} data={data}>{tabs}</QualifyingToFinish>;
  }
  if (view === "Grid to finish") {
    const changes = data.meetings.flatMap(meeting => meeting.sessions.filter(session => session.name === "Race").flatMap(session =>
      (session.grid ?? []).flatMap(grid => {
        const row = session.results.find(result => result.driver_number === grid.driver_number);
        const change = row && positionChange(grid.grid_position, row.position, row.dns || row.dsq);
        return change != null ? [{ meeting, session, row, grid, change: Number(change) }] : [];
      }))).filter(row => direction === "Gained" ? row.change > 0 : row.change < 0)
      .sort((a, b) => direction === "Gained" ? b.change - a.change : a.change - b.change);
    return <>
      <div className="view-toolbar">{tabs}
        <Segments values={["Gained", "Lost"]} value={direction} setValue={setDirection} /></div>
      <DataTable key={direction} rows={changes.map(({ meeting, session, row, grid, change }) => ({
        key: `${session.key}:${grid.driver_number}`, cells: cells({
          Driver: <DriverName data={data} number={grid.driver_number} session={session} />, Weekend: meeting.name,
          Grid: grid.grid_position, Finish: row?.position, Change: change > 0 ? "+" + change : change,
        }),
      }))} empty="Verified starting grids and race results are required." />
    </>;
  }
  const sessions = data.meetings.flatMap(row => row.sessions.filter(session => session.name === "Race" && session.results.length));
  const byDriver = Map.groupBy(sessions.flatMap(session => session.results), row => row.driver_number);
  const rows = [...byDriver].map(([number, results]) => {
    const positions = results.flatMap(row => row.position !== null && !row.dsq && !row.dns ? [row.position] : []);
    return { number, starts: results.filter(row => row.dns === false).length, positions,
      wins: positions.filter(position => position === 1).length,
      podiums: positions.filter(position => position <= 3).length,
      verifiedStarts: results.every(row => row.dns !== null) };
  }).sort((a, b) => b.wins - a.wins || b.podiums - a.podiums);
  return <>
    <div className="view-toolbar">{tabs}
      <span className="toolbar-note">Grand Prix results · {sessions.length} recorded rounds</span></div>
    <DataTable rows={rows.map(row => ({
      key: row.number, cells: cells({ Driver: <DriverName data={data} number={row.number} />,
        Team: data.drivers[row.number]?.team_name, Starts: row.verifiedStarts ? row.starts : null,
        Wins: row.positions.length ? row.wins : null, Podiums: row.positions.length ? row.podiums : null,
        "Best finish": row.positions.length ? `P${Math.min(...row.positions)}` : null,
      }),
    }))} empty="Driver statistics require recorded Grand Prix results." />
  </>;
}

function signedChange(value: number | null) {
  return value !== null && value > 0 ? `+${value}` : value;
}

function QualifyingToFinish({ data, children }: { data: Season; children: ReactNode }) {
  const [view, setView] = useState("Season summary");
  const [driver, setDriver] = useState("");
  const changes = qualifyingToFinish(data.meetings);
  const summaries = summarizeQualifyingToFinish(changes).map(row => ({
    ...row, name: (row.race.roster[row.number] ?? data.drivers[row.number])?.full_name ?? `#${row.number}`,
  })).sort((a, b) => a.name.localeCompare(b.name) || a.number - b.number);
  const selectedDriver = summaries.some(row => String(row.number) === driver) ? driver : "";
  const details = view === "Race details";
  const rows = details
    ? changes.filter(row => !selectedDriver || String(row.number) === selectedDriver).map(row => ({
      key: `${row.race.key}:${row.number}`,
      cells: cells({
        Weekend: row.meeting.name,
        Driver: <DriverName data={data} number={row.number} session={row.race} />,
        Qualifying: row.qualifyingPosition, Finish: row.finish, "Position change": signedChange(row.positionChange),
        "Qualifying points baseline": row.baseline, "Race points": row.points, "Points change": signedChange(row.pointsChange),
      }),
    }))
    : summaries.toSorted((a, b) => (b.points.net ?? -Infinity) - (a.points.net ?? -Infinity)).map(row => ({
      key: row.number,
      cells: cells({
        Driver: <DriverName data={data} number={row.number} session={row.race} />,
        "Places gained": row.positions.gained, "Places lost": row.positions.lost,
        "Net places": signedChange(row.positions.net), "Position comparisons": row.positions.compared,
        "Points gained": row.points.gained, "Points lost": row.points.lost,
        "Net points": signedChange(row.points.net), "Points comparisons": row.points.compared,
      }),
    }));

  return <>
    <div className="view-toolbar">{children}
      <Segments values={["Season summary", "Race details"]} value={view} setValue={setView} />
      {details && <label>Driver<select value={selectedDriver} onChange={event => setDriver(event.target.value)}>
        <option value="">All drivers</option>
        {summaries.map(row => <option key={row.number} value={row.number}>{row.name}</option>)}
      </select></label>}
      <span className="toolbar-note">Qualifying points baseline uses standard Grand Prix points.</span>
    </div>
    <DataTable key={`${view}:${selectedDriver}`} wide rows={rows}
      empty="Comparable Grand Prix qualifying and race results are unavailable." />
  </>;
}

export function HeadToHead({ data }: { data: Season }) {
  const [kind, setKind] = useState("Race");
  const [condition, setCondition] = useState("Overall");
  const [format, setFormat] = useState("Combined");
  const [selected, setSelected] = useState("");
  const pairs = new Map<string, { first: number; second: number; firstWins: number; secondWins: number; team: string; total: number }>();
  const pattern = kind === "Race" ? /^(race|sprint)$/i : /qualif|shootout/i;
  for (const meeting of data.meetings) for (const session of meeting.sessions) {
    if (!pattern.test(session.name) || (condition !== "Overall" && session.condition !== condition)) continue;
    const sprint = /sprint/i.test(session.name);
    if ((format === "Sprint" && !sprint) || (format === "Grand Prix" && sprint)) continue;
    const groups = Map.groupBy(session.results.filter(row => session.roster[row.driver_number]?.team_name),
      row => session.roster[row.driver_number].team_name!);
    for (const [team, group] of groups) {
      if (group.length !== 2) continue;
      const [first, second] = [...group].sort((a, b) => a.driver_number - b.driver_number);
      if (first.position === null && second.position === null) continue;
      const key = `${team}:${first.driver_number}:${second.driver_number}`;
      const pair = pairs.get(key) ?? { first: first.driver_number, second: second.driver_number, firstWins: 0, secondWins: 0, team, total: 0 };
      const left = first.position ?? Infinity;
      const right = second.position ?? Infinity;
      pair.firstWins += Number(left < right);
      pair.secondWins += Number(right < left);
      pair.total++;
      pairs.set(key, pair);
    }
  }
  return <>
    <div className="view-toolbar"><Segments values={["Race", "Qualifying"]} value={kind} setValue={setKind} />
      <label>Format<select value={format} onChange={event => setFormat(event.target.value)}><option>Combined</option><option>Grand Prix</option><option>Sprint</option></select></label>
      <label>Conditions<select value={condition} onChange={event => setCondition(event.target.value)}><option>Overall</option><option>Dry</option><option>Wet</option></select></label></div>
    {selected && pairs.has(selected) ? <TeammateDetails key={selected} data={data} pair={pairs.get(selected)!}
      kind={kind.toLowerCase()} format={format.toLowerCase().replace(" ", "-")} condition={condition} onBack={() => setSelected("")} />
      : <DataTable key={`${kind}${condition}${format}`} rows={[...pairs.entries()].sort((a, b) => b[1].total - a[1].total).map(([key, row]) => ({
      key, cells: cells({ Constructor: row.team, Driver: <DriverName data={data} number={row.first} />,
        Score: <span className="versus" style={{ borderColor: data.teams[row.team] }}>{row.firstWins} <span>:</span> {row.secondWins}</span>,
        Teammate: <DriverName data={data} number={row.second} />, Sessions: row.total,
        ...(local || data.archive ? { Details: <button onClick={() => setSelected(key)}>Compare</button> } : {}),
      }),
    }))} empty="No comparable teammate results are available for this selection." />}
  </>;
}

type MetricRow = { metric: string; first: Record<string, string>; second: Record<string, string> };

function TeammateDetails({ data, pair, kind, format, condition, onBack }: {
  data: Season; pair: { first: number; second: number; team: string }; kind: string; format: string; condition: string; onBack: () => void;
}) {
  const [comparison, setComparison] = useState<{ key: string; rows: MetricRow[]; message?: string }>();
  const key = `${pair.team}:${pair.first}:${pair.second}:${kind}:${format}`;
  const current = comparison?.key === key ? comparison : undefined;
  useEffect(() => {
    const controller = new AbortController();
    const params = new URLSearchParams({ team: pair.team, first: String(pair.first), second: String(pair.second), kind, format });
    const path = `teammates/${data.season}`;
    const load = local
      ? request<{ rows: MetricRow[] }>(`${path}?${params}`, { signal: controller.signal }).then(result => result.rows)
      : request<Record<string, MetricRow[]>>(path, { signal: controller.signal }).then(result => result[key] ?? []);
    load.then(rows => setComparison({ key, rows }))
      .catch(error => { if (!controller.signal.aborted) setComparison({ key, rows: [], message: error.message }); });
    return () => controller.abort();
  }, [data.season, key, kind, format, pair.team, pair.first, pair.second]);
  return <>
    <div className="view-toolbar"><button onClick={onBack}>Back to all teams</button></div>
    <DataTable key={condition} empty={current ? current.message ?? "No teammate metrics are available." : "Reading teammate comparison…"} rows={(current?.rows ?? []).filter(row =>
      [row.first[condition], row.second[condition]].some(value => value && value !== dash)).map(row => ({
      key: row.metric, cells: cells({
        Metric: row.metric, [data.drivers[pair.first]?.full_name ?? "#" + pair.first]: row.first[condition],
        [data.drivers[pair.second]?.full_name ?? "#" + pair.second]: row.second[condition],
      }),
    }))} />
  </>;
}

export function PitStops({ data }: { data: Season }) {
  const [key, setKey] = useState(0);
  const weekends = data.meetings.filter(meeting => meeting.sessions.some(session => session.name === "Race" && session.pits.length));
  const rows = weekends.filter(meeting => !key || meeting.key === key).flatMap(meeting =>
    meeting.sessions.filter(session => session.name === "Race").flatMap(session =>
      session.pits.map((pit, index) => ({ meeting, session, pit, key: `${session.key}:${index}` })))).sort((a, b) =>
    a.pit.stop_duration_seconds - b.pit.stop_duration_seconds);
  return <>
    <div className="view-toolbar"><label>Weekend<select value={key} onChange={event => setKey(Number(event.target.value))}>
      <option value="0">All recorded rounds</option>{weekends.map(meeting => <option value={meeting.key} key={meeting.key}>{meeting.name}</option>)}
    </select></label><span className="toolbar-note">Stationary time · {weekends.length} recorded Grand Prix</span></div>
    <DataTable key={key} rows={rows.map(({ meeting, session, pit, key }, index) => ({
      key, cells: cells({ Rank: index + 1, Driver: <DriverName data={data} number={pit.driver_number} session={session} />,
        Weekend: meeting.name, Lap: pit.lap_number, "Stop time": <strong>{pit.stop_duration_seconds.toFixed(2)} s</strong>,
      }),
    }))} empty="No verified stationary stop durations are available." />
  </>;
}
