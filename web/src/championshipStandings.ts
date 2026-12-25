import type { FinalRange, Season, Session, Standing } from "./data";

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
