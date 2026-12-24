import { useEffect, useRef, useState } from "react";
import { geoGraticule10, geoOrthographic, geoPath } from "d3-geo";
import { Minus, Plus } from "lucide-react";
import { feature, mesh } from "topojson-client";
import type { GeometryCollection, Topology } from "topojson-specification";
import atlas from "world-atlas/countries-110m.json";
import type { Meeting } from "./data";

const map = atlas as unknown as Topology<{ land: GeometryCollection; countries: GeometryCollection }>;
const land = feature(map, map.objects.land);
const borders = mesh(map, map.objects.countries, (left, right) => left !== right);
const graticule = geoGraticule10();
const maxZoom = 4;
const coordinates = (meeting: Meeting): [number, number] | null =>
  meeting.lon === null || meeting.lat === null ? null : [meeting.lon, meeting.lat];

export function Globe({ meetings, selected, current, onSelect }: {
  meetings: Meeting[];
  selected: Meeting;
  current: Meeting;
  onSelect: (meeting: Meeting) => void;
}) {
  const [rotation, setRotation] = useState<[number, number]>([-10, -20]);
  const [zoom, setZoom] = useState(1);
  const svg = useRef<SVGSVGElement>(null);
  const gesture = useRef<{ x: number; y: number; moved: boolean } | null>(null);
  const touches = useRef(new Map<number, [number, number]>());
  const suppressClick = useRef(false);
  const changeZoom = (factor: number) => setZoom(value => Math.max(1, Math.min(maxZoom, value * factor)));
  useEffect(() => {
    const element = svg.current!;
    const wheel = (event: WheelEvent) => {
      if (event.ctrlKey || !event.deltaY) return;
      event.preventDefault();
      changeZoom(event.deltaY < 0 ? 1.15 : 1 / 1.15);
    };
    element.addEventListener("wheel", wheel, { passive: false });
    return () => element.removeEventListener("wheel", wheel);
  }, []);
  useEffect(() => {
    const place = coordinates(selected);
    if (place) setRotation([-place[0], -place[1]]);
  }, [selected.id, selected.lon, selected.lat]);
  const projection = geoOrthographic().scale(222 * zoom).translate([250, 250]).rotate(rotation)
    .clipExtent([[0, 0], [500, 500]]);
  const path = geoPath(projection);
  const move = (x: number, y: number) => setRotation(([lon, lat]) => [lon + x, Math.max(-85, Math.min(85, lat + y))]);
  const markers = meetings.filter(meeting => meeting.status !== "cancelled").sort((left, right) =>
    Number(left.id === selected.id) - Number(right.id === selected.id));
  const endGesture = (pointer: number) => { touches.current.delete(pointer); gesture.current = null; };
  return <>
  <svg ref={svg} className="globe" viewBox="0 0 500 500" role="group" aria-label="Interactive race globe"
    tabIndex={0} onKeyDown={event => {
      const step = { ArrowLeft: [-12, 0], ArrowRight: [12, 0], ArrowUp: [0, -12], ArrowDown: [0, 12] }[event.key];
      if (step) { event.preventDefault(); move(step[0], step[1]); }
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
      move(dx * 0.45 / zoom, -dy * 0.45 / zoom);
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
    <circle className="globe-rim" cx="250" cy="250" r={224 * zoom} fill="url(#ocean)" />
    <path d={path(land) ?? ""} fill="#50636a" stroke="#688088" strokeWidth=".55" />
    <path d={path(borders) ?? ""} fill="none" stroke="#b3c5ca" strokeOpacity=".8" strokeWidth=".8" />
    <path d={path(graticule) ?? ""} fill="none" stroke="#adbfcc" strokeOpacity=".17" strokeWidth=".55" />
    <circle cx="250" cy="250" r={221.8 * zoom} fill="url(#shade)" pointerEvents="none" />
    {markers.map(meeting => {
      const place = coordinates(meeting);
      if (!place) return null;
      const point = path({ type: "Point", coordinates: place });
      if (!point) return null;
      const [x, y] = projection(place)!;
      const chosen = meeting.id === selected.id;
      return <g key={meeting.id} className={`marker ${chosen ? "chosen" : ""} ${meeting.id === current.id ? "current" : ""}`}
        transform={`translate(${x},${y})`} role="button" aria-label={meeting.name} aria-pressed={chosen} tabIndex={0}
        onClick={() => { if (!suppressClick.current) onSelect(meeting); }}
        onKeyDown={event => {
          if (event.key === "Enter" || event.key === " ") { event.preventDefault(); onSelect(meeting); }
        }}>
        <title>{meeting.name}</title>
        <circle r={chosen ? 15 : 10} className="marker-hit" />
        {chosen && <circle r="12" className="marker-ring" />}
        <circle r={chosen ? 6.5 : 4.5} className="marker-core" />
      </g>;
    })}
  </svg>
  <div className="globe-zoom" role="group" aria-label="Globe zoom">
    <button className="icon-button" aria-label="Zoom out" disabled={zoom <= 1} onClick={() => changeZoom(1 / 1.35)}><Minus size={16} /></button>
    <button className="icon-button" aria-label="Zoom in" disabled={zoom >= maxZoom} onClick={() => changeZoom(1.35)}><Plus size={16} /></button>
  </div>
  </>;
}
