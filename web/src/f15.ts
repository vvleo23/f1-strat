type ScoringRow = {
  session_id: string; session_kind: string; driver_number: number; full_name: string | null;
  team_name: string; position: number | null; dnf: boolean | null; dns: boolean | null; dsq: boolean | null;
};

export function scoreF15(rows: ScoringRow[], points: Record<string, number[]>, teams: string[], drivers: string[]) {
  const places = new Map<string, number>();
  const ordered = rows.filter(row => !teams.includes(row.team_name) && !drivers.includes(String(row.driver_number)))
    .sort((left, right) => (left.position ?? Infinity) - (right.position ?? Infinity));
  const results = ordered.map(row => {
    const classified = row.position !== null && !row.dns && !row.dsq;
    const place = classified ? (places.get(row.session_id) ?? 0) + 1 : null;
    if (place !== null) places.set(row.session_id, place);
    return {
      session_id: row.session_id, session_kind: row.session_kind, driver_number: row.driver_number,
      full_name: row.full_name, team_name: row.team_name, position: row.position,
      f1_5_position: place, f1_5_points: place === null ? 0 : points[row.session_kind]?.[place - 1] ?? 0,
      result_status: row.dsq ? "DSQ" : row.dns ? "DNS" : row.dnf ? "DNF" : classified ? "Classified" : "Unclassified",
    };
  });

  function standings<T extends "driver_number" | "team_name">(field: T) {
    const entries = Map.groupBy(results, row => row[field]);
    const totals = [...entries].map(([key, rows]) => {
      const countback: number[] = [];
      for (const row of rows) {
        if (row.session_kind === "race" && row.f1_5_position !== null) {
          const index = row.f1_5_position - 1;
          countback[index] = (countback[index] ?? 0) + 1;
        }
      }
      return { key, countback, points: rows.reduce((total, row) => total + row.f1_5_points, 0) };
    });
    const compare = (left: typeof totals[number], right: typeof totals[number]) => {
      if (left.points !== right.points) return right.points - left.points;
      for (let i = 0; i < Math.max(left.countback.length, right.countback.length); i++) {
        const difference = (right.countback[i] ?? 0) - (left.countback[i] ?? 0);
        if (difference) return difference;
      }
      return 0;
    };
    let rank = 0;
    return totals.sort((left, right) => compare(left, right) || (left.key < right.key ? -1 : 1)).map((row, i) => {
      if (!i || compare(totals[i - 1], row)) rank = i + 1;
      return { [field]: row.key, rank, f1_5_points: row.points };
    });
  }

  return { results, driverStandings: standings("driver_number"), constructorStandings: standings("team_name") };
}

export type F15ScoringRows = ScoringRow[];
