export type Status = "available" | "partial" | "stale" | "unavailable";
export type Driver = {
  driver_number: number;
  full_name: string | null;
  name_acronym: string | null;
  team_name: string | null;
};
export type Result = {
  driver_number: number;
  position: number | null;
  points: number | null;
  number_of_laps: number | null;
  duration_raw: string | null;
  gap_to_leader_raw: string | null;
  dnf: boolean | null;
  dns: boolean | null;
  dsq: boolean | null;
};
export type Pit = { driver_number: number; lap_number: number | null; stop_duration_seconds: number };
export type Session = {
  id: string;
  key: number;
  name: string;
  type: string;
  start: string | null;
  end: string | null;
  status: string;
  dataStatus: Status;
  canLoad: boolean;
  replay: boolean;
  replayFormat?: "gzip";
  prediction?: boolean;
  radio?: boolean;
  condition: string | null;
  roster: Record<number, Driver>;
  results: Result[];
  grid?: { driver_number: number; grid_position: number | null }[];
  pits: Pit[];
};
export type Meeting = {
  id: string;
  key: number;
  round?: number;
  name: string;
  country: string | null;
  countryCode: string | null;
  circuit: string | null;
  circuitId?: string | null;
  locationConflict?: boolean;
  location: string | null;
  start: string | null;
  end: string | null;
  status: string;
  lon: number | null;
  lat: number | null;
  elevation: number | null;
  lengthKm: number | null;
  sessions: Session[];
};
export type Standing = {
  driver_number?: number;
  team_name?: string;
  position_current: number;
  points_current: number;
  session_id: string;
};
export type FinalRange = {
  session_id?: string;
  points_current?: number;
  position_current: number;
  best_position: number;
  worst_position: number;
} & ({ driver_number: number } | { team_name: string });
export type Season = {
  version: 1;
  season: number;
  asOf: string;
  demo: boolean;
  showcase?: { race: number; qualifying: number };
  archive?: { scoringAvailable: number; scoringTotal: number; live?: boolean; errors?: string[] };
  meetings: Meeting[];
  drivers: Record<number, Driver>;
  teams: Record<string, string>;
  constructorStandings: { rows: Standing[]; history: Standing[] };
  driverStandings: { rows: Standing[]; history: Standing[] };
  ranges: FinalRange[];
  rangeMissing: string[];
  constructorRanges?: FinalRange[];
  constructorRangeMissing?: string[];
};
export type Car = [number, number | null, number | null, number | null, number | null, string | null];
export type ReplayData = {
  version: 1;
  session: number;
  status: Status;
  start: string;
  end: string;
  frames: { time: string; cars: Car[] }[];
  drivers: (Pick<Driver, "driver_number" | "name_acronym" | "full_name"> & { team_colour?: string })[];
  events: {
    race_control: { release: string; message: string | null; flag: string | null }[];
    weather: { release: string; air_temperature: number | null; track_temperature: number | null; rainfall: number | null }[];
    forecast: { release: string; valid_time: string; temperature_2m: number | null; precipitation: number | null }[];
    pit: { release: string; driver_number: number; lap_number: number | null; stop_duration_seconds: number | null }[];
    stints: { release: string; driver_number: number; compound: string | null }[];
  };
};
export type Job = { job_id: string; status: string; error?: string };
export type JobAction = "core" | "reload" | "replay" | "weekend" | "team_radio" | "race_strategy" | "qualifying_prediction";
export const local = import.meta.env.MODE !== "pages";
export const dash = "—";

export async function request<T>(path: string, init?: RequestInit, compressed = false): Promise<T> {
  const packed = !local && compressed;
  const url = local ? `/api/${path}` : `${import.meta.env.BASE_URL}data/${path}.json${packed ? ".gz" : ""}`;
  const response = await fetch(url, init);
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.error || "This data is unavailable.");
  }
  const json = packed && response.body ? new Response(response.body.pipeThrough(new DecompressionStream("gzip"))) : response;
  const body = await json.json();
  if ("version" in body && body.version !== 1) throw new Error("This data version is unsupported.");
  return body;
}

export function currentMeeting(meetings: Meeting[], now = Date.now()) {
  const active = meetings.filter(meeting => meeting.start && meeting.status !== "cancelled" && meeting.status !== "postponed");
  return active.find(meeting => Date.parse(meeting.start!) <= now && meeting.end && Date.parse(meeting.end) >= now)
    ?? active.find(meeting => Date.parse(meeting.start!) > now)
    ?? active.at(-1)
    ?? meetings[0];
}

export function currentSession(meeting: Meeting) {
  const now = Date.now();
  const active = meeting.sessions.filter(session => session.status !== "cancelled");
  return active.find(session => session.start && session.end && Date.parse(session.start) <= now && Date.parse(session.end) >= now)
    ?? active.find(session => session.start && Date.parse(session.start) > now)
    ?? active.find(session => session.name.toLowerCase() === "race")
    ?? active.at(-1)
    ?? meeting.sessions[0];
}

export function latestResult(meetings: Meeting[]) {
  let latest: { meeting: Meeting; session: Session } | undefined;
  let latestStart = -Infinity;
  for (const meeting of meetings) {
    if (meeting.status === "cancelled" || meeting.status === "postponed") continue;
    for (const session of meeting.sessions) {
      if (!session.results.length || session.status === "cancelled" || session.status === "postponed") continue;
      const start = Date.parse(session.start ?? session.end ?? meeting.start ?? "");
      if (!latest || start >= latestStart) {
        latest = { meeting, session };
        latestStart = Number.isFinite(start) ? start : -Infinity;
      }
    }
  }
  return latest;
}

export function replaySelection(meetings: Meeting[], meetingKey?: number, sessionKey?: number, allowDownload = local) {
  const linkedMeeting = meetings.find(meeting => meetingKey === undefined
    ? meeting.sessions.some(session => session.key === sessionKey) : meeting.key === meetingKey);
  const available = (session: Session) => session.status !== "cancelled" && session.status !== "postponed"
    && (session.replay || session.radio || (allowDownload && session.canLoad));
  const start = (value: string | null) => Date.parse(value ?? "") || -Infinity;
  const weekends = [...meetings].sort((a, b) => start(b.start) - start(a.start)).map(meeting => ({
    meeting,
    sessions: meeting.sessions.filter(session => (meeting === linkedMeeting && session.key === sessionKey)
      || (meeting.status !== "cancelled" && meeting.status !== "postponed" && available(session)))
      .sort((a, b) => start(a.start) - start(b.start)),
  })).filter(weekend => weekend.sessions.length || weekend.meeting === linkedMeeting);
  const choices = weekends.flatMap(weekend => weekend.sessions.map(session => ({ weekend, session })))
    .sort((a, b) => start(b.session.end ?? b.session.start) - start(a.session.end ?? a.session.start));
  const eligible = choices.filter(choice => !linkedMeeting || choice.weekend.meeting === linkedMeeting);
  const selected = eligible.find(choice => choice.session.key === sessionKey)
    ?? eligible.find(choice => choice.session.replay)
    ?? eligible.find(choice => choice.session.radio)
    ?? eligible[0];
  return { weekends, weekend: selected?.weekend ?? weekends.find(row => row.meeting === linkedMeeting), session: selected?.session };
}

export function day(value: string | null, utc = false) {
  return value ? new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: utc ? "UTC" : undefined }).format(new Date(value)) : dash;
}

export function time(value: string | null, utc = false) {
  return value ? new Intl.DateTimeFormat("en-GB", {
    weekday: "short", hour: "2-digit", minute: "2-digit", timeZone: utc ? "UTC" : undefined,
  }).format(new Date(value)) : dash;
}

export function sessionName(name: string) {
  return name.replace(/^Practice ([123])$/, "FP$1").replace(/^Sprint Shootout$/, "Sprint Qualifying");
}

export function flagCode(code: string | null) {
  const country = code?.trim().toUpperCase() ?? "";
  const iso = ({ GBR: "GB", USA: "US", NED: "NL", MON: "MC", UAE: "AE", KSA: "SA", SGP: "SG", AUS: "AU", CHN: "CN", JPN: "JP", ITA: "IT", ESP: "ES", AUT: "AT", BEL: "BE", HUN: "HU", AZE: "AZ", CAN: "CA", MEX: "MX", BRA: "BR", QAT: "QA", BRN: "BH", BHR: "BH", MYS: "MY" } as Record<string, string>)[country] ?? country;
  return /^[A-Z]{2}$/.test(iso) ? iso : null;
}

export function flag(code: string | null) {
  const iso = flagCode(code);
  return iso ? [...iso].map(value => String.fromCodePoint(127397 + value.charCodeAt(0))).join("") : "";
}
