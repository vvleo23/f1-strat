import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { CSSProperties, ReactNode } from "react";
import { ArrowDown, ArrowUp, Flag, BarChart3, ChevronDown, Trophy } from "lucide-react";
import { dash, local, request, sessionName, time } from "./data";
import type { FinalRange, Meeting, Season, Session, Standing } from "./data";
import { constructorContributions, driverStandingSummary, worldChampion } from "./championshipStandings";
import { ConstructorPoints } from "./ConstructorPoints";
import { qualifyingToFinish, summarizeQualifyingToFinish } from "./qualifyingToFinish";
import { TeamMark, TeamName } from "./TeamMark";

type Column = { label: string; value: ReactNode };
type Row = { key: string | number; cells: Column[]; champion?: boolean; className?: string };
type DriverProps = { data: Season; number: number; session?: Session; showTeam?: boolean };
export const neutral = "#8895a4";

export function DriverName({ data, number, session, showTeam }: DriverProps) {
  const driver = session?.roster[number] ?? data.drivers[number];
  const team = session ? session.roster[number]?.team_name : driver?.team_name;
  return <span className="competitor">{showTeam ? team && <TeamMark name={team} color={data.teams[team]} />
    : <i style={{ backgroundColor: data.teams[driver?.team_name ?? ""] ?? neutral }} />}
    {driver?.full_name ?? `#${number}`}</span>;
}

export function Empty({ text }: { text: string }) {
  return <div className="empty"><BarChart3 size={22} aria-hidden="true" /><p>{text}</p></div>;
}

export function DataTable({ rows, empty, scrollLabel = "Table" }: {
  rows: Row[]; empty: string; scrollLabel?: string;
}) {
  return <div className="data-table">
    <div className="table-viewport" role="region" aria-label={scrollLabel} tabIndex={rows.length ? 0 : undefined}>
      {rows.length ? <table>
        <thead><tr>{rows[0].cells.map(cell => <th key={cell.label} scope="col">{cell.label}</th>)}</tr></thead>
        <tbody>{rows.map(row =>
          <tr key={row.key} className={row.champion ? "champion-row" : row.className}>
            {row.cells.map(cell => <td key={cell.label}>{cell.value ?? dash}</td>)}</tr>)}</tbody>
      </table> : <Empty text={empty} />}
    </div>
  </div>;
}

const cells = (values: Record<string, ReactNode>) => Object.entries(values).map(([label, value]) => ({ label, value }));
const matches = (query: string, ...fields: (string | number | null | undefined)[]) =>
  fields.join(" ").toLowerCase().includes(query.trim().toLowerCase());

function TableSearch({ value, onChange, label }: { value: string; onChange: (value: string) => void; label: string }) {
  return <input className="table-search" type="search" aria-label={label} placeholder={label} value={value}
    onChange={event => onChange(event.target.value)} />;
}

export function Results({ data, meeting, session, utc, onMeeting, onSession }: {
  data: Season; meeting?: Meeting; session?: Session; utc: boolean;
  onMeeting: (meeting: Meeting) => void; onSession: (session: Session) => void;
}) {
  const [query, setQuery] = useState("");
  const qualifying = /qualif|shootout/i.test(session?.name ?? "");
  const grid = new Map(session?.grid?.map(row => [row.driver_number, row.grid_position]));
  const withGrid = grid.size > 0;
  const qualiRanks = new Map(meeting?.sessions.find(row => row.name.toLowerCase() === "qualifying")
    ?.results.map(row => [row.driver_number, row.position]));
  const withQuali = !withGrid && session?.name === "Race" && qualiRanks.size > 0;
  const roster = (number: number) => session?.roster[number] ?? data.drivers[number];
  const rows = [...session?.results ?? []].sort((a, b) => (a.position ?? Infinity) - (b.position ?? Infinity))
    .filter(row => matches(query, roster(row.driver_number)?.full_name, roster(row.driver_number)?.team_name, row.driver_number))
    .map(row => {
      const team = roster(row.driver_number)?.team_name;
      const start = withGrid ? grid.get(row.driver_number) : qualiRanks.get(row.driver_number);
      const gain = positionGain(start, row.position, row.dns || row.dsq);
      return {
        key: row.driver_number,
        cells: cells({
          Position: row.position,
          Driver: <DriverName data={data} number={row.driver_number} session={session} />,
          Team: team && <TeamName name={team} color={data.teams[team]} />,
          ...(withGrid || withQuali ? { [withGrid ? "Grid" : "Qualifying"]: start, Change: gain === null ? null :
            <span className={gain > 0 ? "standing-increase" : gain < 0 ? "standing-decrease" : undefined}>{signedChange(-gain)}</span> } : {}),
          [qualifying ? "Time" : "Time / gap"]: qualifying
            ? formatQualifying(row.duration_raw)
            : row.gap_to_leader_raw ?? row.duration_raw,
          ...(qualifying ? {} : { Points: row.points }),
          Status: row.dsq ? "DSQ" : row.dns ? "DNS" : row.dnf ? "DNF" : dash,
        }),
      };
    });
  return <>
    <div className="view-toolbar">
      <label>Weekend<select className="selection-control" value={meeting?.key ?? ""} onChange={event => {
        const choice = data.meetings.find(row => row.key === Number(event.target.value));
        if (choice) onMeeting(choice);
      }}>{data.meetings.map(row => <option key={row.key} value={row.key}>{row.name}</option>)}</select></label>
      <label>Session<select value={session?.key ?? ""} onChange={event => {
        const choice = meeting?.sessions.find(row => row.key === Number(event.target.value));
        if (choice) onSession(choice);
      }}>{meeting?.sessions.map(row => <option key={row.key} value={row.key}>{sessionName(row.name)}</option>)}</select></label>
      <TableSearch value={query} onChange={setQuery} label="Find driver or team" />
      {session && <span className="toolbar-note"><Flag size={14} /> {time(session.start, utc)} · {session.dataStatus}</span>}
    </div>
    <DataTable key={`${session?.key}:${query}`} rows={rows} empty={query.trim() ? "No matching results." : "Results are unavailable for this session."} scrollLabel="Session results" />
  </>;
}

function positionGain(grid: number | null | undefined, finish: number | null, excluded: boolean | null) {
  if (!grid || !finish || excluded) return null;
  return grid - finish;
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

const signedPoints = new Intl.NumberFormat("en", { maximumFractionDigits: 2, signDisplay: "exceptZero" });
const deltaClass = (change: number) => `standing-delta${change > 0 ? " standing-increase" : change < 0 ? " standing-decrease" : ""}`;

function StandingPosition({ rank, change }: { rank: number; change?: number | null }) {
  if (change == null) return rank;
  const label = change === 0 ? "Position unchanged since the previous weekend" :
    `${Math.abs(change)} ${Math.abs(change) === 1 ? "place" : "places"} ${change > 0 ? "gained" : "lost"} since the previous weekend`;
  return <span className="standing-entry">{rank}<span className={deltaClass(change)} title={label}>
    <span className="visually-hidden">{label}</span>
    {change > 0 ? <ArrowUp size={13} aria-hidden="true" /> : change < 0 ? <ArrowDown size={13} aria-hidden="true" /> : null}
    <span aria-hidden="true">{change === 0 ? dash : Math.abs(change)}</span>
  </span></span>;
}

export function Standings({ data, drivers }: { data: Season; drivers: boolean }) {
  const [tab, setTab] = useState("Standings");
  const [query, setQuery] = useState("");
  const payload = drivers ? data.driverStandings : data.constructorStandings;
  const ranges = drivers ? data.ranges : data.constructorRanges ?? [];
  const missing = drivers ? data.rangeMissing : data.constructorRangeMissing ?? [];
  const rows = [...payload.rows].sort((a, b) => a.position_current - b.position_current);
  const eligible = data.meetings.flatMap(meeting => meeting.sessions.map(session => ({ session, meeting })));
  const source = eligible.find(row => row.session.id === rows[0]?.session_id);
  const champion = tab === "Standings" ? worldChampion(data, rows, ranges) : undefined;
  const driverSummary = drivers && tab === "Standings" && source ? driverStandingSummary(data, source) : undefined;
  const contributions = !drivers && tab === "Standings" && source ? constructorContributions(data, source.session) : undefined;
  return <>
    <div className="view-toolbar"><Segments values={["Standings", "Progression", "Final ranges"]}
      value={tab} setValue={setTab} />
      {tab === "Standings" && <TableSearch value={query} onChange={setQuery} label={drivers ? "Find driver or team" : "Find team"} />}
      {source && tab === "Standings" && <span className="toolbar-note">After {source.meeting.name} · {source.session.name}</span>}
      {tab === "Final ranges" && missing.length > 0 &&
        <span className="toolbar-note warning">{missing.length} scoring sessions missing from the snapshot</span>}
    </div>
    {tab === "Standings" && <DataTable key={query} scrollLabel={drivers ? "Driver standings" : "Constructor standings"} rows={rows.filter(row =>
      matches(query, standingName(data, row), row.driver_number, data.drivers[row.driver_number ?? -1]?.team_name)).map(row => {
      const number = row.driver_number;
      const team = row.team_name ?? "";
      const driverTeam = number === undefined ? undefined : (source?.session.roster[number] ?? data.drivers[number])?.team_name;
      const summary = number === undefined ? undefined : driverSummary?.get(number);
      const shares = contributions?.teams.get(team);
      return {
        key: number ?? row.team_name ?? row.position_current,
        champion: row === champion,
        cells: cells({ Position: drivers ? <StandingPosition rank={row.position_current} change={summary?.positionChange} /> : row.position_current,
          ...(drivers ? { "No.": number } : {}),
          [drivers ? "Driver" : "Constructor"]: <span className="standing-entry">
            {number === undefined ? row.team_name && <TeamName name={row.team_name} color={data.teams[row.team_name]} />
              : <DriverName data={data} number={number} session={source?.session} />}
            {row === champion && <span className="champion-badge"><Trophy size={12} aria-hidden="true" />World champion</span>}
          </span>,
          ...(drivers ? { Team: driverTeam && <TeamName name={driverTeam} color={data.teams[driverTeam]} />,
            "GP starts": summary?.partialStarts && summary.starts !== null
              ? <span title="Verified Grand Prix starts with incomplete race data">≥{summary.starts}</span> : summary?.starts } : {}),
          Points: summary?.pointsChange != null ? <span className="standing-entry"><strong>{row.points_current}</strong>
            <span className={deltaClass(summary.pointsChange)} title="Change in championship points this weekend">
              {signedPoints.format(summary.pointsChange)}</span></span> : <strong>{row.points_current ?? dash}</strong>,
          ...(!drivers ? { "Driver points": shares && contributions
            ? <ConstructorPoints team={team} teamColor={data.teams[team]} drivers={shares} official={row.points_current} partial={contributions.partial} /> : dash } : {}),
        }),
      };
    })} empty={query.trim() ? "No matching standings." : "No verified standings snapshot is available."} />}
    {tab === "Progression" && <Progression data={data} history={payload.history} />}
    {tab === "Final ranges" && <Ranges data={data} ranges={ranges} />}
  </>;
}

function Progression({ data, history }: { data: Season; history: Standing[] }) {
  const viewport = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const element = viewport.current;
    if (element) element.scrollLeft = element.scrollWidth;
  }, [data.season, history]);
  if (!history.length) return <Empty text="No standings progression is available." />;
  const rounds = new Map(data.meetings.flatMap(meeting => meeting.sessions.map(session => [session.id, meeting.round] as const)));
  const yMax = Math.max(2, ...history.map(row => row.position_current));
  const xMax = Math.max(2, ...history.map(row => rounds.get(row.session_id) ?? 0));
  const series = Map.groupBy(history, row => row.driver_number ?? row.team_name ?? "");
  const teams = [...series.keys()].filter((key): key is string => typeof key === "string" && !!key).sort();
  return <><div className="progression">
    <div className="progression-axis" aria-hidden="true">{Array.from({ length: yMax }, (_, i) =>
      (i === 0 || (i + 1) % (yMax > 12 ? 5 : 2) === 0 || i === yMax - 1) &&
        <span key={i} style={{ top: `${(28 + i * 292 / (yMax - 1)) / 365 * 100}%` }}>P{i + 1}</span>)}
    </div>
    <div className="progression-viewport" ref={viewport} tabIndex={0} role="region" aria-label="Championship position by round"
      style={{ "--round-count": xMax } as CSSProperties}>
    <svg viewBox="0 0 810 365" preserveAspectRatio="none" aria-hidden="true">
      {Array.from({ length: yMax }, (_, i) => <line key={i} x1="15" x2="795" y1={28 + i * 292 / (yMax - 1)} y2={28 + i * 292 / (yMax - 1)} />)}
      {Array.from({ length: xMax }, (_, i) => <text key={i} x={15 + i * 780 / (xMax - 1)} y="345" textAnchor="middle">{i + 1}</text>)}
      {[...series].map(([key, values]) => {
        const team = typeof key === "number" ? data.drivers[key]?.team_name : key;
        const color = data.teams[team ?? ""] ?? neutral;
        const points = values.flatMap(row => {
          const round = rounds.get(row.session_id);
          return round ? [[15 + (round - 1) * 780 / (xMax - 1), 28 + (row.position_current - 1) * 292 / (yMax - 1), round, row.position_current]] : [];
        }).sort((a, b) => a[2] - b[2]);
        return <g key={key} style={{ color }}>
          {points.slice(1).map((point, index) => point[2] === points[index][2] + 1 && <path key={index}
            d={`M${points[index][0]} ${points[index][1]}L${point[0]} ${point[1]}`} stroke="currentColor" fill="none" />)}
          {points.map(([x, y, round, position]) => <circle key={round} cx={x} cy={y} r="3.7" fill="currentColor">
            <title>{standingName(data, values[0])} · Round {round} · P{position}</title></circle>)}
        </g>;
      })}
    </svg></div>
    <span className="progression-caption">Round · Rank after each recorded Grand Prix</span>
  </div>{teams.length > 0 && <ul className="progression-teams" aria-label="Constructor chart legend" tabIndex={0}>
    {teams.map(name => <li key={name}><span className="chart-team-color" style={{ backgroundColor: data.teams[name] ?? neutral }} />
      <TeamName name={name} color={data.teams[name]} /></li>)}
  </ul>}</>;
}

function Ranges({ data, ranges }: { data: Season; ranges: FinalRange[] }) {
  const max = Math.max(2, ...ranges.map(row => row.worst_position));
  const percent = (position: number) => (position - 1) * 100 / (max - 1);
  return <DataTable rows={ranges.map(row => {
    const identity = "driver_number" in row
      ? { key: row.driver_number, team: data.drivers[row.driver_number]?.team_name, cells: { "No.": row.driver_number, Driver: <DriverName data={data} number={row.driver_number} /> } }
      : { key: row.team_name, team: row.team_name, cells: { Constructor: <TeamName name={row.team_name} color={data.teams[row.team_name]} /> } };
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
        const change = row && positionGain(grid.grid_position, row.position, row.dns || row.dsq);
        return change != null ? [{ meeting, session, row, grid, change }] : [];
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
    return { number, team: data.drivers[number]?.team_name, starts: results.filter(row => row.dns === false).length, positions,
      wins: positions.filter(position => position === 1).length,
      podiums: positions.filter(position => position <= 3).length,
      verifiedStarts: results.every(row => row.dns !== null) };
  }).sort((a, b) => b.wins - a.wins || b.podiums - a.podiums);
  return <>
    <div className="view-toolbar">{tabs}
      <span className="toolbar-note">Grand Prix results · {sessions.length} recorded rounds</span></div>
    <DataTable rows={rows.map(row => ({
      key: row.number, cells: cells({ Driver: <DriverName data={data} number={row.number} />,
        Team: row.team && <TeamName name={row.team} color={data.teams[row.team]} />, Starts: row.verifiedStarts ? row.starts : null,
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
    <DataTable key={`${view}:${selectedDriver}`} rows={rows}
      empty="Comparable Grand Prix qualifying and race results are unavailable." />
  </>;
}

export function HeadToHead({ data }: { data: Season }) {
  const [kind, setKind] = useState("Race");
  const [condition, setCondition] = useState("Overall");
  const [format, setFormat] = useState("Combined");
  const [selected, setSelected] = useState("");
  const [query, setQuery] = useState("");
  const [expandedTeams, setExpandedTeams] = useState(() => new Map<string, boolean>());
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
  const rankedPairs = [...pairs].sort(([, left], [, right]) => right.total - left.total
    || left.team.localeCompare(right.team) || left.first - right.first || left.second - right.second);
  const byTeam = Map.groupBy(rankedPairs, ([, row]) => row.team);
  const matchesPair = ([, row]: (typeof rankedPairs)[number]) =>
    matches(query, row.team, data.drivers[row.first]?.full_name, data.drivers[row.second]?.full_name);
  const pairingRow = ([key, row]: (typeof rankedPairs)[number], constructor: ReactNode, className?: string): Row => ({
    key,
    className,
    cells: cells({ Constructor: constructor, Driver: <DriverName data={data} number={row.first} />,
      Score: <span className="versus" style={{ borderColor: data.teams[row.team] }}>{row.firstWins} <span>:</span> {row.secondWins}</span>,
      Teammate: <DriverName data={data} number={row.second} />, Sessions: row.total,
      ...(local || data.archive ? { Details: <button onClick={() => setSelected(key)}>Compare</button> } : {}),
    }),
  });
  const rows = [...byTeam].flatMap(([team, [main, ...others]]) => {
    const additional = others.filter(matchesPair);
    if (!matchesPair(main) && !additional.length) return [];
    const expanded = expandedTeams.get(team) ?? (additional.length > 0 && !matches(query, team));
    const name = <TeamName name={team} color={data.teams[team]} />;
    const constructor = additional.length ? <button type="button" className="pairing-toggle" aria-expanded={expanded}
      aria-label={`Additional pairings for ${team}`} onClick={() => setExpandedTeams(current => new Map(current).set(team, !expanded))}>
      <ChevronDown size={14} aria-hidden="true" />{name}</button> : <span className="pairing-team">{name}</span>;
    return [pairingRow(main, constructor), ...(expanded ? additional.map(pair =>
      pairingRow(pair, <span className="visually-hidden">{team}</span>, "pairing-detail")) : [])];
  });
  return <>
    <div className="view-toolbar"><Segments values={["Race", "Qualifying"]} value={kind} setValue={setKind} />
      <label>Format<select value={format} onChange={event => setFormat(event.target.value)}><option>Combined</option><option>Grand Prix</option><option>Sprint</option></select></label>
      <label>Conditions<select value={condition} onChange={event => setCondition(event.target.value)}><option>Overall</option><option>Dry</option><option>Wet</option></select></label>
      {!selected && <TableSearch value={query} onChange={value => { setQuery(value); setExpandedTeams(new Map()); }}
        label="Find driver or team" />}</div>
    {selected && pairs.has(selected) ? <TeammateDetails key={selected} data={data} pair={pairs.get(selected)!}
      kind={kind.toLowerCase()} format={format.toLowerCase().replace(" ", "-")} condition={condition} onBack={() => setSelected("")} />
      : <DataTable key={`${kind}:${condition}:${format}:${query}`} scrollLabel="Teammate comparisons" rows={rows}
        empty="No comparable teammate results are available for this selection." />}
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
    <div className="view-toolbar"><button onClick={onBack}>Back to all teams</button>
      <TeamName name={pair.team} color={data.teams[pair.team]} /></div>
    <DataTable key={condition} scrollLabel="Teammate metrics" empty={current ? current.message ?? "No teammate metrics are available." : "Reading teammate comparison…"} rows={(current?.rows ?? []).filter(row =>
      [row.first[condition], row.second[condition]].some(value => value && value !== dash)).map(row => ({
      key: row.metric, cells: cells({
        Metric: row.metric, [data.drivers[pair.first]?.full_name ?? "#" + pair.first]: row.first[condition],
        [data.drivers[pair.second]?.full_name ?? "#" + pair.second]: row.second[condition],
      }),
    }))} />
  </>;
}

function TeamFilter({ teams, value, colors, onChange }: {
  teams: string[]; value: string; colors: Season["teams"]; onChange: (team: string) => void;
}) {
  const menu = useRef<HTMLDetailsElement>(null);
  const summary = useRef<HTMLElement>(null);
  function close() {
    if (menu.current) menu.current.open = false;
    summary.current?.focus();
  }
  return <details className="team-filter" ref={menu} onBlur={event => {
    if (!event.currentTarget.contains(event.relatedTarget)) event.currentTarget.open = false;
  }} onKeyDown={event => {
    if (event.key === "Escape" && event.currentTarget.open) { event.preventDefault(); close(); }
  }}>
    <summary ref={summary} aria-label={`Team filter: ${value || "All teams"}`}>
      {value ? <TeamName name={value} color={colors[value]} /> : "All teams"}<ChevronDown size={14} aria-hidden="true" />
    </summary>
    <div className="team-filter-options" role="group" aria-label="Team options">{["", ...teams].map(name =>
      <button key={name} type="button" aria-pressed={name === value} onClick={() => { onChange(name); close(); }}>
        {name ? <TeamName name={name} color={colors[name]} /> : "All teams"}</button>)}</div>
  </details>;
}

export function PitStops({ data }: { data: Season }) {
  const [key, setKey] = useState(0);
  const [team, setTeam] = useState("");
  const [query, setQuery] = useState("");
  const weekends = data.meetings.filter(meeting => meeting.sessions.some(session => session.name === "Race" && session.pits.length));
  const rows = weekends.filter(meeting => !key || meeting.key === key).flatMap(meeting =>
    meeting.sessions.filter(session => session.name === "Race").flatMap(session =>
      session.pits.map((pit, index) => ({ meeting, session, pit, driver: session.roster[pit.driver_number], key: `${session.key}:${index}` })))).sort((a, b) =>
    a.pit.stop_duration_seconds - b.pit.stop_duration_seconds).map((row, index) => ({ ...row, rank: index + 1 }));
  const teams = [...new Set(rows.flatMap(row => row.driver?.team_name ? [row.driver.team_name] : []))].sort();
  const visible = rows.filter(row => (!team || row.driver?.team_name === team)
    && matches(query, row.driver?.full_name ?? data.drivers[row.pit.driver_number]?.full_name, row.pit.driver_number));
  return <>
    <div className="view-toolbar"><label>Weekend<select className="selection-control" value={key} onChange={event => { setKey(Number(event.target.value)); setTeam(""); }}>
      <option value="0">All recorded rounds</option>{weekends.map(meeting => <option value={meeting.key} key={meeting.key}>{meeting.name}</option>)}
    </select></label><TeamFilter teams={teams} value={team} colors={data.teams} onChange={setTeam} />
    <TableSearch value={query} onChange={setQuery} label="Find driver" />
    <span className="toolbar-note">Stationary time · {weekends.length} recorded Grand Prix</span></div>
    <DataTable key={`${key}:${team}:${query}`} scrollLabel="Pit stops" rows={visible.map(({ meeting, session, pit, key, rank }) => ({
      key, cells: cells({ Rank: rank, Driver: <DriverName data={data} number={pit.driver_number} session={session} showTeam />,
        Weekend: meeting.name, Lap: pit.lap_number, "Stop time": <strong>{pit.stop_duration_seconds.toFixed(2)} s</strong>,
      }),
    }))} empty="No verified stationary stop durations are available." />
  </>;
}
