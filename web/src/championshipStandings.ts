import { isScheduled } from "./calendarFlyover";
import type { FinalRange, Meeting, Season, Session, Standing } from "./data";

const scoringSession = (session: Session) => /^(race|sprint)$/i.test(session.name) && session.status !== "cancelled";

export function worldChampion(data: Season, rows: Standing[], ranges: FinalRange[]) {
  const leader = rows.find(row => row.position_current === 1);
  if (!leader || rows.length < 2 || rows.some(row => row.session_id !== leader.session_id)) return undefined;
  const locked = ranges.find(row => row.session_id === leader.session_id && row.position_current === 1
    && row.best_position === 1 && row.worst_position === 1 && row.points_current === leader.points_current
    && ("driver_number" in row ? row.driver_number === leader.driver_number : row.team_name === leader.team_name));
  if (locked && ranges.length === rows.length) return leader;

  const archive = data.archive;
  if (archive?.errors?.length !== 0 || !archive.scoringTotal || archive.scoringAvailable !== archive.scoringTotal) return undefined;
  const scored = data.meetings.flatMap(meeting => meeting.sessions.filter(scoringSession));
  const finale = scored.find(session => session.id === leader.session_id);
  return finale?.end && scored.length === archive.scoringTotal && scored.every(session => session.end
    && Date.parse(session.end) <= Date.parse(finale.end!)) ? leader : undefined;
}

export function driverStandingSummary(data: Season, through: { meeting: Meeting; session: Session }) {
  const cutoff = Date.parse(through.session.end ?? "");
  const scored = data.meetings.filter(isScheduled).flatMap(meeting => meeting.sessions.filter(session =>
    scoringSession(session) && isScheduled(session)).map(session => ({ meeting, session, end: Date.parse(session.end ?? "") })))
    .filter(({ end }) => end <= cutoff).sort((a, b) => a.end - b.end);
  const weekend = scored.filter(({ meeting }) => meeting.id === through.meeting.id);
  const weekendStart = weekend[0];
  const previous = weekendStart && scored.findLast(({ end, meeting }) => end < weekendStart.end && meeting.id !== through.meeting.id);
  const baseline = new Map(data.driverStandings.history.filter(row => row.session_id === previous?.session.id)
    .map(row => [row.driver_number, row]));
  const weekendResults = weekend.map(({ session }) => new Map(session.results.map(row => [row.driver_number, row.points])));

  const starts = new Map<number, number>();
  const uncertain = new Set<number>();
  let raceMissing = data.demo;
  for (const { session } of scored) {
    if (session.name.toLowerCase() !== "race") continue;
    if (!session.results.length) raceMissing = true;
    const results = new Map(session.results.map(result => [result.driver_number, result]));
    for (const driver of Object.values(session.roster)) {
      if (!results.has(driver.driver_number)) uncertain.add(driver.driver_number);
    }
    for (const result of results.values()) {
      const number = result.driver_number;
      if (result.dns === false) starts.set(number, (starts.get(number) ?? 0) + 1);
      if (result.dns == null) uncertain.add(number);
    }
  }

  return new Map(data.driverStandings.rows.flatMap(row => {
    const number = row.driver_number;
    if (number === undefined || row.session_id !== through.session.id || !weekendStart) return [];
    const before = baseline.get(number);
    const recorded = weekendResults.map(results => results.get(number))
      .filter((points): points is number => typeof points === "number" && Number.isFinite(points));
    const partialStarts = raceMissing || uncertain.has(number);
    const count = starts.get(number) ?? 0;
    return [[number, {
      starts: count || !partialStarts ? count : null,
      partialStarts,
      pointsChange: before && Number.isFinite(before.points_current) && Number.isFinite(row.points_current)
        ? row.points_current - before.points_current
        : recorded.length === weekend.length ? recorded.reduce((total, points) => total + points, 0) : null,
      positionChange: before && before.position_current > 0 && row.position_current > 0
        ? before.position_current - row.position_current : null,
    }] as const];
  }));
}

export type DriverContribution = { number: number; name: string | null; points: number };

export function constructorContributions(data: Season, through: Session) {
  const cutoff = Date.parse(through.end ?? "");
  const teams = new Map<string, Map<number, DriverContribution>>();
  let partial = false;
  for (const meeting of data.meetings) {
    if (meeting.status === "cancelled" || meeting.status === "postponed") continue;
    for (const session of meeting.sessions) {
      const end = Date.parse(session.end ?? "");
      if (!scoringSession(session) || session.status === "postponed" || !(end <= cutoff)) continue;
      if (!session.results.length) partial = true;
      for (const result of session.results) {
        const number = result.driver_number;
        const driver = session.roster[number];
        const team = driver?.team_name;
        const points = result.points;
        if (!team || points === null || !Number.isFinite(points) || points < 0) {
          partial = true;
          continue;
        }
        const contributions = teams.get(team) ?? new Map<number, DriverContribution>();
        const previous = contributions.get(number);
        contributions.set(number, {
          number, name: driver.full_name ?? previous?.name ?? data.drivers[number]?.full_name ?? null,
          points: (previous?.points ?? 0) + points,
        });
        teams.set(team, contributions);
      }
    }
  }
  return { teams, partial };
}
