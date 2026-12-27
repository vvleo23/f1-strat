import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode, RefObject } from "react";
import { geoDistance, geoGraticule10, geoOrthographic, geoPath } from "d3-geo";
import { Globe2, Minus, Plane, Plus, Square } from "lucide-react";
import { feature, mesh } from "topojson-client";
import type { GeometryCollection, Topology } from "topojson-specification";
import atlas from "world-atlas/countries-110m.json";
import { flightStop, isScheduled, projectLeg } from "./calendarFlyover";
import type { calendarFlyover } from "./calendarFlyover";
import type { Meeting } from "./data";
import { useGlobeFlight } from "./useGlobeFlight";

const map = atlas as unknown as Topology<{ land: GeometryCollection; countries: GeometryCollection }>;
const land = feature(map, map.objects.land);
const borders = mesh(map, map.objects.countries, (left, right) => left !== right);
const graticule = geoGraticule10();
const maxZoom = 4;

type MapBounds = { left: number; right: number; top: number; bottom: number };
type ProjectedMarker = { meeting: Meeting; x: number; y: number };

function spreadMarkers(markers: ProjectedMarker[], chosenId: string, bounds: MapBounds) {
  const placed: (ProjectedMarker & { anchorX: number; anchorY: number })[] = [];
  for (const marker of markers) {
    const { x: anchorX, y: anchorY, meeting } = marker;
    const isFree = (x: number, y: number) => placed.every(other =>
      Math.hypot(x - other.x, y - other.y) >= (other.meeting.id === chosenId ? 17 : 13)
    );
    let position = marker;
    if (!isFree(anchorX, anchorY)) {
      search: for (const offset of [8, 16, 24, 32]) {
        for (let step = 0; step < 12; step++) {
          const angle = step * Math.PI / 6;
          const x = anchorX + offset * Math.cos(angle);
          const y = anchorY + offset * Math.sin(angle);
          if (x >= bounds.left + 8 && x <= bounds.right - 8 && y >= bounds.top + 8 && y <= bounds.bottom - 8 && isFree(x, y)) {
            position = { meeting, x, y };
            break search;
          }
        }
      }
    }
    placed.push({ ...position, anchorX, anchorY });
  }
  return placed.sort((left, right) => Number(left.meeting.id === chosenId) - Number(right.meeting.id === chosenId));
}

export function Globe({ season, meetings, selected, current, calendar, defaultOpening, onSelect, mapFrame, children }: {
  season: number;
  meetings: Meeting[];
  selected: Meeting;
  current: Meeting;
  calendar: ReturnType<typeof calendarFlyover>;
  defaultOpening: boolean;
  onSelect: (meeting: Meeting) => void;
  mapFrame: RefObject<HTMLDivElement | null>;
  children?: ReactNode;
}) {
  const selectedStop = useMemo(() => flightStop(selected), [selected]);
  const openingFrom = useMemo(() => flightStop(defaultOpening ? calendar.openingFrom : undefined), [calendar.openingFrom, defaultOpening]);
  const { frame, playing, play, stop, rotate } = useGlobeFlight(selectedStop, openingFrom);
  const route = calendar.route.flatMap(meeting => {
    const mapped = flightStop(meeting);
    return mapped ? [mapped] : [];
  });
  const [zoom, setZoom] = useState(1);
  const [size, setSize] = useState<{ width: number; height: number; bounds?: MapBounds }>({ width: 800, height: 640 });
  const svg = useRef<SVGSVGElement>(null);
  const gesture = useRef<{ x: number; y: number; moved: boolean } | null>(null);
  const touches = useRef(new Map<number, [number, number]>());
  const suppressClick = useRef(false);
  const changeZoom = useCallback((factor: number) => {
    stop();
    setZoom(value => Math.max(1, Math.min(maxZoom, value * factor)));
  }, [stop]);
  useEffect(() => {
    const element = svg.current!;
    const inner = mapFrame.current!;
    const resize = new ResizeObserver(() => {
      const { left, top, width, height } = element.getBoundingClientRect();
      const box = inner.getBoundingClientRect();
      if (width > 0 && height > 0) {
        setSize({ width, height, bounds: { left: box.left - left, right: box.right - left, top: box.top - top, bottom: box.bottom - top } });
      }
    });
    resize.observe(element);
    resize.observe(inner);
    const wheel = (event: WheelEvent) => {
      if (event.ctrlKey || !event.deltaY) return;
      event.preventDefault();
      changeZoom(event.deltaY < 0 ? 1.15 : 1 / 1.15);
    };
    element.addEventListener("wheel", wheel, { passive: false });
    return () => {
      resize.disconnect();
      element.removeEventListener("wheel", wheel);
    };
  }, [changeZoom, mapFrame]);
  const { width, height } = size;
  const bounds = size.bounds ?? { left: 0, right: width, top: 0, bottom: height };
  const cx = (bounds.left + bounds.right) / 2;
  const cy = (bounds.top + bounds.bottom) / 2;
  const cameraZoom = frame.flight ? zoom + (frame.flight.zoom - zoom) * frame.flight.weight : zoom;
  const fit = Math.min((bounds.right - bounds.left) / 2, (bounds.bottom - bounds.top) / 2) - 16;
  const radius = Math.max(1, Math.min(width * .44, height * .41, fit)) * cameraZoom;
  const [lon, lat] = frame.center;
  const projection = useMemo(() => geoOrthographic().scale(radius).translate([cx, cy]).rotate([-lon, -lat]), [radius, cx, cy, lon, lat]);
  const [landPath, bordersPath, gridPath] = useMemo(() => {
    const path = geoPath(projection);
    return [path(land), path(borders), path(graticule)];
  }, [projection]);
  const origin: [number, number] = [cx, cy];
  const trail = frame.trail.filter(leg => leg.from.scheduled && leg.to.scheduled);
  const visited = new Set(trail.flatMap(leg => [leg.from.id, leg.to.id]));
  const flight = frame.flight;
  const active = flight?.leg.from.scheduled && flight.leg.to.scheduled
    ? projectLeg(flight.leg, flight.progress, projection, frame.center, origin) : undefined;
  let jetTransform: string | undefined;
  if (active && flight) {
    const point = active.project(flight.progress);
    if (point) {
      const before = active.project(Math.max(0, flight.progress - .015)) ?? point;
      const after = active.project(Math.min(1, flight.progress + .015)) ?? point;
      const heading = Math.atan2(after[1] - before[1], after[0] - before[0]) * 180 / Math.PI;
      jetTransform = `translate(${point[0]},${point[1]}) rotate(${heading}) scale(.8)`;
    }
  }
  const chosenId = frame.reached ?? selected.id;
  const markers = meetings.flatMap(meeting => {
    const mapped = flightStop(meeting);
    return mapped ? [{ meeting, place: mapped.point }] : [];
  });
  const projectedMarkers = markers.flatMap(({ meeting, place }) => {
    if (geoDistance(frame.center, place) >= Math.PI / 2) return [];
    const [x, y] = projection(place)!;
    return x >= 0 && y >= 0 && x <= width && y <= height ? [{ meeting, x, y }] : [];
  }).sort((left, right) => Number(right.meeting.id === chosenId) - Number(left.meeting.id === chosenId));
  const visibleMarkers = spreadMarkers(projectedMarkers, chosenId, bounds);
  const endGesture = (pointer: number) => { touches.current.delete(pointer); gesture.current = null; };
  return <>
  <div className="schedule-heading">
    <p className="eyebrow"><Globe2 size={14} /> {season} season</p>
    <div className="schedule-title">
      <h1>Race calendar</h1>
      <button className="icon-button flyover-button" type="button" disabled={!playing && route.length < 2}
        aria-label={playing ? "Stop season flyover" : "Play season flyover"}
        title={playing ? "Stop season flyover" : "Play season flyover"} onClick={() => {
          if (playing) stop();
          else play(route, current.id, () => { if (selected.id !== current.id) onSelect(current); });
        }}>{playing ? <Square size={13} aria-hidden="true" /> : <Plane size={15} aria-hidden="true" />}</button>
      {children}
    </div>
  </div>
  <svg ref={svg} className="globe" viewBox={`0 0 ${width} ${height}`} role="group" aria-label="Interactive race globe"
    tabIndex={0} onKeyDown={event => {
      const step = { ArrowLeft: [-12, 0], ArrowRight: [12, 0], ArrowUp: [0, -12], ArrowDown: [0, 12] }[event.key];
      if (step) { event.preventDefault(); rotate(step[0], step[1]); }
    }}
    onPointerDown={event => {
      if (event.pointerType === "touch") {
        touches.current.set(event.pointerId, [event.clientX, event.clientY]);
        if (touches.current.size > 1) {
          gesture.current = null;
          suppressClick.current = true;
          return;
        }
      } else if (event.button !== 0) return;
      gesture.current = { x: event.clientX, y: event.clientY, moved: false };
      suppressClick.current = false;
    }} onPointerMove={event => {
      const before = touches.current.get(event.pointerId);
      if (before) {
        const after: [number, number] = [event.clientX, event.clientY];
        touches.current.set(event.pointerId, after);
        const other = [...touches.current].find(([id]) => id !== event.pointerId)?.[1];
        if (other) {
          const previousDistance = Math.hypot(before[0] - other[0], before[1] - other[1]);
          const distance = Math.hypot(after[0] - other[0], after[1] - other[1]);
          if (previousDistance && distance) changeZoom(distance / previousDistance);
          return;
        }
      }
      const drag = gesture.current;
      if (!drag) return;
      const dx = event.clientX - drag.x;
      const dy = event.clientY - drag.y;
      if (!drag.moved && Math.abs(dx) + Math.abs(dy) < 4) return;
      if (!drag.moved) event.currentTarget.setPointerCapture(event.pointerId);
      gesture.current = { x: event.clientX, y: event.clientY, moved: true };
      suppressClick.current = true;
      rotate(dx * 0.45 / zoom, -dy * 0.45 / zoom);
    }} onPointerUp={event => endGesture(event.pointerId)} onPointerCancel={event => endGesture(event.pointerId)}
    onPointerLeave={event => endGesture(event.pointerId)}>
    <defs>
      <radialGradient id="ocean" cx="33%" cy="28%" r="79%">
        <stop stopColor="#354654" /><stop offset=".52" stopColor="#1c2a35" /><stop offset="1" stopColor="#0d131b" />
      </radialGradient>
      <radialGradient id="shade" cx="31%" cy="28%" r="75%">
        <stop stopColor="#bdd4dd" stopOpacity=".09" /><stop offset=".55" stopColor="#0a111a" stopOpacity="0" />
        <stop offset="1" stopColor="#060b10" stopOpacity=".62" />
      </radialGradient>
    </defs>
    <circle className="globe-rim" cx={cx} cy={cy} r={radius} fill="url(#ocean)" />
    <path d={landPath ?? ""} fill="#50636a" stroke="#688088" strokeWidth=".55" />
    <path d={bordersPath ?? ""} fill="none" stroke="#b3c5ca" strokeOpacity=".8" strokeWidth=".8" />
    <path d={gridPath ?? ""} fill="none" stroke="#adbfcc" strokeOpacity=".17" strokeWidth=".55" />
    <circle cx={cx} cy={cy} r={radius} fill="url(#shade)" pointerEvents="none" />
    {zoom > 1 && <circle className="globe-focus-ring" cx={cx} cy={cy} r={23} />}
    <g className="flyover-route" aria-hidden="true">
      {trail.map(leg => <path key={`${leg.from.id}:${leg.to.id}`}
        d={projectLeg(leg, 1, projection, frame.center, origin).path} />)}
      {active && <path className="flyover-active-leg" d={active.path} />}
    </g>
    <g className="marker-leaders" aria-hidden="true">
      {visibleMarkers.map(({ meeting, x, y, anchorX, anchorY }) => (x !== anchorX || y !== anchorY)
        && <line key={meeting.id} x1={anchorX} y1={anchorY} x2={x} y2={y} />)}
    </g>
    {visibleMarkers.map(({ meeting, x, y }) => {
      const chosen = meeting.id === chosenId;
      const upcoming = calendar.upcoming.has(meeting.id);
      const inactive = !isScheduled(meeting);
      const status = inactive ? meeting.status === "cancelled" ? "Cancelled" : "Postponed" : upcoming ? "Upcoming weekend" : undefined;
      return <g key={meeting.id} className={`marker${chosen ? " chosen" : ""}${meeting.id === current.id ? " current" : ""}${upcoming ? " upcoming" : ""}${visited.has(meeting.id) ? " visited" : ""}`}
        transform={`translate(${x},${y})`} role="button" aria-label={meeting.name} aria-pressed={meeting.id === selected.id} tabIndex={0}
        aria-description={status}
        onClick={event => {
          if (suppressClick.current) return;
          if (!event.detail) { onSelect(meeting); return; }
          const box = svg.current!.getBoundingClientRect();
          const px = (event.clientX - box.left) * width / box.width;
          const py = (event.clientY - box.top) * height / box.height;
          let closest = meeting;
          let distance = Math.hypot(x - px, y - py);
          for (const candidate of visibleMarkers) {
            const gap = Math.hypot(candidate.x - px, candidate.y - py);
            if (gap < distance && gap <= (candidate.meeting.id === chosenId ? 15 : 10)) {
              closest = candidate.meeting;
              distance = gap;
            }
          }
          onSelect(closest);
        }}
        onKeyDown={event => {
          if (event.key === "Enter" || event.key === " ") { event.preventDefault(); onSelect(meeting); }
        }}>
        <title>{status ? `${meeting.name} · ${status}` : meeting.name}</title>
        <circle r={chosen ? 15 : 10} className="marker-hit" />
        {chosen && <>
          <circle r="10" className="marker-wave" />
          <circle r="10" className="marker-wave delayed" />
          <circle r="10" className="marker-ring" />
        </>}
        {inactive ? <path className="marker-inactive" d="M-3.5,-3.5 L3.5,3.5 M-3.5,3.5 L3.5,-3.5" />
          : <circle r={chosen ? 6.5 : 4.5} className="marker-core" />}
      </g>;
    })}
    {jetTransform && <g className="flyover-jet" aria-hidden="true" transform={jetTransform}>
      <path d="M13,0 Q10,-2.6 6,-2.6 H3 L-5,-12 H-8 L-4.5,-2.6 -8,-1.8 -11,-6.2 H-13 L-12,0 -13,6.2 H-11 L-8,1.8 -4.5,2.6 -8,12 H-5 L3,2.6 H6 Q10,2.6 13,0Z" />
      <path className="flyover-jet-cockpit" d="M8,-1.05 V1.05" />
      <path className="flyover-jet-engines" d="M-2,-4.5 H-4.7 M-2,4.5 H-4.7" />
    </g>}
  </svg>
  <div className="globe-zoom" role="group" aria-label="Globe zoom" style={{ left: cx }}>
    <button className="icon-button" aria-label="Zoom out" disabled={zoom <= 1} onClick={() => changeZoom(1 / 1.35)}><Minus size={16} /></button>
    <button className="icon-button" aria-label="Zoom in" disabled={zoom >= maxZoom} onClick={() => changeZoom(1.35)}><Plus size={16} /></button>
    {markers.some(({ meeting }) => calendar.upcoming.has(meeting.id)) && <span className="globe-upcoming">Upcoming weekend</span>}
  </div>
  </>;
}
