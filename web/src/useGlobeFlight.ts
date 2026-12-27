import { useCallback, useEffect, useRef, useState } from "react";
import { geoInterpolate } from "d3-geo";
import { flightLeg, flightZoom } from "./calendarFlyover";
import type { FlightLeg, FlightStop, Point } from "./calendarFlyover";

type FlightFrame = {
  center: Point;
  trail: FlightLeg[];
  reached?: string;
  flight?: { leg: FlightLeg; progress: number; zoom: number; weight: number };
};

const reduceMotion = "(prefers-reduced-motion: reduce)";

export function useGlobeFlight(selected: FlightStop | null, openingFrom: FlightStop | null) {
  const [frame, setFrame] = useState<FlightFrame>(() => ({
    center: (!window.matchMedia(reduceMotion).matches ? openingFrom?.point : undefined) ?? selected?.point ?? [10, 20],
    trail: [],
  }));
  const [playing, setPlaying] = useState(false);
  const live = useRef(frame);
  const request = useRef<number | undefined>(undefined);
  const selection = useRef<FlightStop | null | undefined>(undefined);
  const tourSelection = useRef<string | undefined>(undefined);

  const show = useCallback((next: FlightFrame) => {
    live.current = next;
    setFrame(next);
  }, []);

  const cancel = useCallback(() => {
    if (request.current !== undefined) cancelAnimationFrame(request.current);
    request.current = undefined;
  }, []);

  const stop = useCallback(() => {
    cancel();
    const { center, trail } = live.current;
    show({ center, trail });
    setPlaying(false);
  }, [cancel, show]);

  const fly = useCallback((stops: FlightStop[], fromCenter: Point, tour = false, finish?: () => void) => {
    cancel();
    const first = stops[0];
    const destination = stops.at(-1)!;
    const legs = stops.slice(1).map((to, i) => flightLeg(stops[i], to));
    if (!legs.length || window.matchMedia(reduceMotion).matches) {
      show({ center: destination.point, trail: legs });
      setPlaying(false);
      finish?.();
      return;
    }

    const visible = tour ? first.point : fromCenter;
    let trail: FlightLeg[] = [];
    let index = 0;
    let leg = legs[0];
    let camera = geoInterpolate(visible, leg.to.point);
    let start = performance.now() + (tour ? 180 : 0);
    let duration = (tour ? 820 : 950) + (tour ? 530 : 1000) * leg.distance / Math.PI;
    show({ center: visible, trail, reached: first.id });
    setPlaying(tour);

    function tick(now: number) {
      if (now >= start) {
        const progress = Math.min(1, (now - start) / duration);
        if (progress === 1) {
          trail = [...trail, leg];
          show({ center: leg.to.point, trail, reached: leg.to.id });
          index++;
          if (index === legs.length) {
            request.current = undefined;
            setPlaying(false);
            finish?.();
            return;
          }
          leg = legs[index];
          camera = leg.position;
          start = now + 180;
          duration = 820 + 530 * leg.distance / Math.PI;
        } else {
          const eased = progress * progress * (3 - 2 * progress);
          show({ center: camera(eased), trail, reached: leg.from.id,
            flight: { leg, progress, zoom: flightZoom(leg.distance), weight: Math.sin(Math.PI * progress) } });
        }
      }
      request.current = requestAnimationFrame(tick);
    }
    request.current = requestAnimationFrame(tick);
  }, [cancel, show]);

  useEffect(() => {
    const previous = selection.current;
    selection.current = selected;
    if (selected?.id === tourSelection.current && selected) {
      tourSelection.current = undefined;
      return;
    }
    tourSelection.current = undefined;
    if (previous?.id === selected?.id && previous?.point[0] === selected?.point[0] && previous?.point[1] === selected?.point[1]) return;
    if (!selected) {
      stop();
      return;
    }
    if (previous === undefined && openingFrom) fly([openingFrom, selected], openingFrom.point);
    else if (previous) fly([previous, selected], live.current.center);
    else fly([selected], live.current.center);
  }, [fly, openingFrom, selected, stop]);

  useEffect(() => cancel, [cancel]);

  function play(stops: FlightStop[], destination: string, finish: () => void) {
    fly(stops, stops[0].point, true, () => {
      if (selection.current?.id !== destination) tourSelection.current = destination;
      finish();
    });
  }

  function rotate(x: number, y: number) {
    cancel();
    const { center: [lon, lat], trail } = live.current;
    show({ center: [(lon - x) % 360, Math.max(-85, Math.min(85, lat - y))], trail });
    setPlaying(false);
  }

  return { frame, playing, play, stop, rotate };
}
