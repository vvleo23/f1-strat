import { useEffect, useRef } from "react";
import { ArrowUpRight, ChevronLeft, ChevronRight, Clock3, Download, Globe2, MapPin, Play } from "lucide-react";
import { Globe } from "./Globe";
import { day, flag, local, sessionName, time } from "./data";
import type { JobAction, Meeting, Season, Session } from "./data";

export function Schedule({ data, meeting, current, session, utc, onMeeting, onSession, onResults, onReplay, onJob, busy, onLocal, onWeather, onPrediction }: {
  data: Season; meeting: Meeting; current: Meeting; session?: Session; utc: boolean;
  onMeeting: (meeting: Meeting) => void; onSession: (session: Session) => void;
  onResults: () => void; onReplay: () => void; onJob: (action: JobAction) => void; busy: boolean;
  onLocal: () => void;
  onWeather: () => void;
  onPrediction: () => void;
}) {
  const rail = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const list = rail.current;
    const card = list?.querySelector<HTMLButtonElement>('[aria-pressed="true"]');
    if (list && card) list.scrollLeft = card.offsetLeft - (list.clientWidth - card.clientWidth) / 2;
  }, [meeting.id]);
  const step = (direction: 1 | -1) => rail.current?.scrollBy({ left: direction * rail.current.clientWidth * .66, behavior: "smooth" });
  const cancelled = meeting.status === "cancelled";
  const selectedIsCurrent = meeting.id === current.id && !!current.end && Date.parse(current.end) >= Date.now();
  const statusLabel = cancelled ? "Cancelled" : selectedIsCurrent ? Date.parse(meeting.start ?? "") > Date.now() ? "Next round" : "Current round" : meeting.status;
  const markerCount = data.meetings.filter(row => row.lat !== null && row.lon !== null && row.status !== "cancelled").length;
  return <section className="schedule" aria-label="Season schedule">
    <div className="schedule-main">
      <div className="schedule-heading">
        <p className="eyebrow"><Globe2 size={14} /> {data.season} season</p>
        <h1>Race calendar</h1>
      </div>
      <div className="globe-stage">
        <Globe meetings={data.meetings} selected={meeting} current={current} onSelect={onMeeting} />
        <div className="globe-hint">Drag to rotate · {markerCount} mapped {markerCount === 1 ? "circuit" : "circuits"}</div>
      </div>
      <aside className="weekend panel" aria-label="Selected weekend">
        <div className="event-heading">
          <div className="event-tags"><span>{meeting.round ? `Round ${String(meeting.round).padStart(2, "0")}` : "Weekend"}</span>
            <span className={`status ${selectedIsCurrent ? "highlight" : ""}`}>{statusLabel}</span></div>
          <h2>{meeting.name}</h2>
          <div className="event-location"><MapPin size={14} /> {[meeting.circuit, meeting.country].filter(Boolean).join(" · ") || "Circuit details unavailable"}</div>
          <div className="event-meta"><strong>{day(meeting.start, utc)} – {day(meeting.end, utc)}</strong>
            {meeting.lat !== null && meeting.lon !== null && <span>{meeting.lat.toFixed(3)}°, {meeting.lon.toFixed(3)}°</span>}
            {meeting.lengthKm !== null && <span>{meeting.lengthKm.toFixed(3)} km</span>}
            {meeting.elevation !== null && <span>Model-grid elevation {Math.round(meeting.elevation)} m</span>}
          </div>
        </div>
        <div className="schedule-label"><h3>Weekend schedule</h3><span><Clock3 size={12} /> {utc ? "UTC" : "Local time"}</span></div>
        <div className="session-list">
          {meeting.sessions.map(row => <button key={row.id} className={`session-row ${row.name === "Race" ? "race" : ""}`} onClick={() => onSession(row)}
            aria-pressed={row.id === session?.id}>
            <span><i className={`data-dot ${row.dataStatus}`} title={`Session data ${row.dataStatus}`} aria-hidden="true" />
              {sessionName(row.name)}<span className="visually-hidden">Data {row.dataStatus}</span></span>
            <time dateTime={row.start ?? undefined}>{row.status === "cancelled" ? "Cancelled" : time(row.start, utc)}</time>
          </button>)}
          {!meeting.sessions.length && <span className="muted">Schedule unavailable</span>}
        </div>
        {session && <div className="event-actions">
          <div className="action-line">
            <button onClick={onResults}>Results <ArrowUpRight size={13} /></button>
            {session.replay ? <button className="primary" onClick={onReplay}><Play size={13} /> Replay</button>
              : local ? <button disabled={busy || !session.canLoad} onClick={() => onJob("replay")}><Download size={13} /> Replay data</button>
              : <button onClick={onLocal}>Local replay <ArrowUpRight size={13} /></button>}
          </div>
          {local && <div className="action-line">
            <button disabled={busy || !session.canLoad} onClick={() => onJob(session.dataStatus === "unavailable" ? "core" : "reload")}>
              <Download size={13} /> {session.dataStatus === "unavailable" ? "Load session" : "Reload session"}</button>
            <button disabled={busy || !meeting.sessions.some(row => row.canLoad)} onClick={() => onJob("weekend")}>Load weekend</button>
          </div>}
          {local && <div className="action-line">
            <button onClick={onWeather}>Weekend weather</button>
            {/qualifying|shootout/i.test(session.name) ? <button onClick={onPrediction}>Qualifying prediction</button>
              : <button disabled={busy || !session.canLoad} onClick={() => onJob("team_radio")}>Download team radio</button>}
          </div>}
        </div>}
      </aside>
    </div>
    <div className="calendar">
      <div className="calendar-label"><span>Season rounds</span><div>
        <button className="icon-button" onClick={() => step(-1)} aria-label="Previous rounds"><ChevronLeft size={17} /></button>
        <button className="icon-button" onClick={() => step(1)} aria-label="Next rounds"><ChevronRight size={17} /></button>
      </div></div>
      <div className="calendar-rail" ref={rail} aria-label="Race weekends">
        {data.meetings.map(row => <button className={`round-card ${row.id === current.id && row.end && Date.parse(row.end) >= Date.now() ? "current" : ""}`}
          key={row.id} aria-pressed={row.id === meeting.id} onClick={() => onMeeting(row)}>
          <span className="round-card-number">{row.round ? `R${String(row.round).padStart(2, "0")}` : "—"}</span>
          <span className="round-card-detail"><strong>{row.name.replace(/ Grand Prix$/, "")}</strong><small>{day(row.start, utc)} – {day(row.end, utc)}</small></span>
          <span className="flag" aria-hidden="true">{flag(row.countryCode)}</span>
        </button>)}
      </div>
    </div>
  </section>;
}
