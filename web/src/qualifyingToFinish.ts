import type { Meeting, Result } from "./data";

const qualifyingPoints = [25, 18, 15, 12, 10, 8, 6, 4, 2, 1];

function classifiedPosition(result: Result) {
  const { position, dns, dsq } = result;
  return position !== null && Number.isInteger(position) && position > 0 && !dns && !dsq ? position : null;
}

export function qualifyingToFinish(meetings: Meeting[]) {
  return meetings.flatMap(meeting => {
    const qualifying = meeting.sessions.find(session => session.name === "Qualifying" && session.status === "completed");
    const race = meeting.sessions.find(session => session.name === "Race" && session.status === "completed");
    if (!qualifying || !race) return [];

    const qualifyingByDriver = new Map(qualifying.results.map(result => [result.driver_number, classifiedPosition(result)]));
    return race.results.flatMap(result => {
      const number = result.driver_number;
      const qualifyingPosition = qualifyingByDriver.get(number);
      if (qualifyingPosition == null) return [];

      const finish = classifiedPosition(result);
      const baseline = qualifyingPoints[qualifyingPosition - 1] ?? 0;
      const points = result.points;
      if (finish === null && points === null) return [];

      return [{ meeting, race, number, qualifyingPosition, finish, baseline, points,
        positionChange: finish === null ? null : qualifyingPosition - finish,
        pointsChange: points === null ? null : points - baseline }];
    });
  }).sort((a, b) => {
    const aDate = a.race.start ?? a.meeting.start ?? "";
    const bDate = b.race.start ?? b.meeting.start ?? "";
    return bDate.localeCompare(aDate) || b.meeting.key - a.meeting.key
      || (a.finish ?? Infinity) - (b.finish ?? Infinity) || a.number - b.number;
  });
}

function summarize(changes: (number | null)[]) {
  let gained = 0;
  let lost = 0;
  let compared = 0;
  for (const change of changes) {
    if (change === null) continue;
    compared += 1;
    gained += Math.max(change, 0);
    lost += Math.max(-change, 0);
  }
  return { gained: compared ? gained : null, lost: compared ? lost : null,
    net: compared ? gained - lost : null, compared };
}

export function summarizeQualifyingToFinish(changes: ReturnType<typeof qualifyingToFinish>) {
  return [...Map.groupBy(changes, row => row.number)].map(([number, rows]) => ({
    number,
    race: rows[0].race,
    positions: summarize(rows.map(row => row.positionChange)),
    points: summarize(rows.map(row => row.pointsChange)),
  }));
}
