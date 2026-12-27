import { geoDistance, geoInterpolate } from "d3-geo";
import type { GeoProjection } from "d3-geo";
import type { Meeting } from "./data";

export type Point = [number, number];
export type FlightStop = { id: string; point: Point; scheduled: boolean };
export type FlightLeg = { from: FlightStop; to: FlightStop; distance: number; position: (t: number) => Point };

export function isScheduled({ status }: { status: string }) {
  return status !== "cancelled" && status !== "postponed";
}

export function calendarFlyover(meetings: Meeting[], now = Date.now()) {
  const weekends = meetings.filter(isScheduled).flatMap(meeting => {
    const sessions = meeting.sessions.filter(isScheduled);
    if (meeting.sessions.length && !sessions.length) return [];
    const starts = sessions.map(session => Date.parse(session.start ?? "")).filter(Number.isFinite);
    const ends = sessions.map(session => Date.parse(session.end ?? "")).filter(Number.isFinite);
    const start = starts.length ? Math.min(...starts) : Date.parse(meeting.start ?? "");
    const end = ends.length ? Math.max(...ends) : Date.parse(meeting.end ?? "");
    return Number.isFinite(start) ? [{ meeting, start, end }] : [];
  }).sort((a, b) => a.start - b.start);

  const active = weekends.findIndex(weekend => weekend.start <= now && now <= weekend.end);
  const next = weekends.findIndex(weekend => weekend.start > now);
  const index = active >= 0 ? active : next >= 0 ? next : weekends.length - 1;
  const current = weekends[index];
  const previous = weekends[index - 1];
  const firstDay = new Date(current?.start ?? NaN).setHours(0, 0, 0, 0);
  return {
    current: current?.meeting,
    openingFrom: previous && previous.end < now && now < firstDay ? previous.meeting : undefined,
    route: weekends.slice(0, index + 1).map(weekend => weekend.meeting),
    upcoming: new Set(weekends.filter(weekend => weekend.start > now).map(weekend => weekend.meeting.id)),
  };
}

export function flightStop(meeting: Meeting | undefined): FlightStop | null {
  if (!meeting || meeting.lon === null || meeting.lat === null
    || Math.abs(meeting.lon) > 180 || Math.abs(meeting.lat) > 90
    || !Number.isFinite(meeting.lon) || !Number.isFinite(meeting.lat)) return null;
  return { id: meeting.id, point: [meeting.lon, meeting.lat], scheduled: isScheduled(meeting) };
}

export function flightLeg(from: FlightStop, to: FlightStop): FlightLeg {
  return { from, to, distance: geoDistance(from.point, to.point), position: geoInterpolate(from.point, to.point) };
}

export function flightZoom(distance: number) {
  const fraction = Math.max(0, Math.min(1, (distance * 180 / Math.PI - 12) / 46));
  return 1.63 - .75 * fraction * fraction * (3 - 2 * fraction);
}

export function projectLeg(leg: FlightLeg, progress: number, projection: GeoProjection, center: Point, origin: Point) {
  const height = .075 * Math.min(1, .23 + leg.distance);
  const project = (fraction: number): Point | null => {
    const place = leg.position(fraction);
    if (geoDistance(center, place) >= Math.PI / 2) return null;
    const [x, y] = projection(place)!;
    const lift = 1 + height * Math.sin(Math.PI * fraction);
    return [origin[0] + (x - origin[0]) * lift, origin[1] + (y - origin[1]) * lift];
  };
  let path = "";
  let visible = false;
  for (let step = 0; step <= 42; step++) {
    const point = project(progress * step / 42);
    if (point) path += `${visible ? "L" : "M"}${point[0].toFixed(1)},${point[1].toFixed(1)}`;
    visible = point !== null;
  }
  return { path, project };
}
