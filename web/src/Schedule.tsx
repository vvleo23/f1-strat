import { useEffect, useRef } from "react";
import { ArrowUpRight, ChevronLeft, ChevronRight, Clock3, Download, MapPin, Play } from "lucide-react";
import type { calendarFlyover } from "./calendarFlyover";
import circuitOutlines from "./circuitOutlines.json";
import { Globe } from "./Globe";
import { day, flag, flagCode, local, sessionName, time } from "./data";
import type { JobAction, Meeting, Season, Session } from "./data";
import { Prediction } from "./LocalAnalysis";
import { DriverName } from "./Analysis";

const outlines: Readonly<Record<string, { path: string }>> = circuitOutlines;

export function Schedule({ data, meeting, current, calendar, defaultOpening, session, utc, onMeeting, onSession, onResults, onReplay, onJob, busy, onLocal, onWeather, onPrediction, predictionSession, revision, repository }: {
  data: Season; meeting: Meeting; current: Meeting; session?: Session; utc: boolean;
  calendar: ReturnType<typeof calendarFlyover>; defaultOpening: boolean;
  onMeeting: (meeting: Meeting) => void; onSession: (session: Session) => void;
  onResults: () => void; onReplay: () => void; onJob: (action: JobAction) => void; busy: boolean;
  onLocal: () => void;
  onWeather: () => void;
  onPrediction: () => void;
  predictionSession?: Session; revision: number; repository: string;
}) {
  const rail = useRef<HTMLDivElement>(null);
  const mapFrame = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const list = rail.current;
    const card = list?.querySelector<HTMLButtonElement>('[aria-pressed="true"]');
    if (list && card) list.scrollLeft = card.offsetLeft - (list.clientWidth - card.clientWidth) / 2;
  }, [meeting.id]);
  const step = (direction: 1 | -1) => rail.current?.scrollBy({ left: direction * rail.current.clientWidth * .66, behavior: "smooth" });
  const roundIndex = data.meetings.findIndex(row => row.id === meeting.id);
  const cancelled = meeting.status === "cancelled";
  const countryFlag = flagCode(meeting.countryCode);
  const outline = meeting.circuitId && !meeting.locationConflict ? outlines[meeting.circuitId] : undefined;
  const selectedIsCurrent = meeting.id === current.id && !!current.end && Date.parse(current.end) >= Date.now();
  const statusLabel = cancelled ? "Cancelled" : selectedIsCurrent ? calendar.upcoming.has(meeting.id) ? "Next round" : "Current round" : meeting.status;
  return <section className="schedule" aria-label="Season schedule">
    <div className="globe-stage">
      <Globe season={data.season} meetings={data.meetings} selected={meeting} current={current} calendar={calendar}
        defaultOpening={defaultOpening} onSelect={onMeeting} mapFrame={mapFrame}>
        <div className="mobile-rounds">
          <button className="icon-button" aria-label="Previous round" disabled={roundIndex <= 0}
            onClick={() => onMeeting(data.meetings[roundIndex - 1])}><ChevronLeft size={17} /></button>
          <select className="selection-control" aria-label="Weekend" value={meeting.key} onChange={event => {
            const choice = data.meetings.find(row => row.key === Number(event.target.value));
            if (choice) onMeeting(choice);
          }}>{data.meetings.map(row => <option key={row.id} value={row.key}>
            {row.round ? `R${String(row.round).padStart(2, "0")} · ` : ""}{row.name}
          </option>)}</select>
          <button className="icon-button" aria-label="Next round" disabled={roundIndex >= data.meetings.length - 1}
            onClick={() => onMeeting(data.meetings[roundIndex + 1])}><ChevronRight size={17} /></button>
        </div>
      </Globe>
    </div>
    <div className={`schedule-main${local ? "" : " public-schedule"}`}>
      <div className="globe-frame" ref={mapFrame} aria-hidden="true" />
      <aside className="weekend panel" aria-label="Selected weekend">
        <div className="event-heading">
          <div className="event-tags"><span>{meeting.round ? `Round ${String(meeting.round).padStart(2, "0")}` : "Weekend"}</span>
            <span className={`status ${selectedIsCurrent ? "highlight" : ""}`}>{statusLabel}</span></div>
          <h2 className="event-title">
            <span className="event-name">
              {countryFlag && <span className="event-flag" aria-hidden="true">
                <img key={countryFlag} src={`https://flagcdn.com/w80/${countryFlag.toLowerCase()}.png`} alt=""
                  referrerPolicy="no-referrer" onError={event => { event.currentTarget.hidden = true; }} />
                <span>{flag(countryFlag)}</span>
              </span>}
              <span>{meeting.name}</span>
            </span>
            {outline && <svg key={meeting.circuitId} className="circuit-preview" viewBox="0 0 100 72" aria-hidden="true">
              <path d={outline.path} />
              <path className="circuit-preview-trace" d={outline.path} pathLength="100" />
            </svg>}
          </h2>
          <div className="event-location"><MapPin size={14} /> {[meeting.circuit, meeting.country].filter(Boolean).join(" · ") || "Circuit details unavailable"}</div>
          <div className="event-meta"><strong>{day(meeting.start, utc)} – {day(meeting.end, utc)}</strong>
            {meeting.lat !== null && meeting.lon !== null && <span>{meeting.lat.toFixed(3)}°, {meeting.lon.toFixed(3)}°</span>}
            {meeting.lengthKm !== null && <span>{meeting.lengthKm.toFixed(3)} km</span>}
            {meeting.elevation !== null && <span>Model-grid elevation {Math.round(meeting.elevation)} m</span>}
          </div>
          {data.archive && <div className="toolbar-note">{data.archive.scoringAvailable}/{data.archive.scoringTotal} scoring sessions · Updated {day(data.asOf, utc)}</div>}
        </div>
        <div className="schedule-label"><h3>Weekend schedule</h3><span><Clock3 size={12} /> {utc ? "UTC" : "Local time"}</span></div>
        <div className="session-list">
          {meeting.sessions.map(row => <button key={row.id} className={`session-row ${row.name === "Race" ? "race" : ""}`} onClick={() => onSession(row)}
            aria-pressed={row.id === session?.id}>
            <span><i className={`data-dot ${row.dataStatus}`} title={`Session data ${row.dataStatus}`} aria-hidden="true" />
              {sessionName(row.name)}<span className="visually-hidden">Data {row.dataStatus}</span></span>
            <time dateTime={row.start ?? undefined}>{row.status === "cancelled" ? "Cancelled"
              : row.start ? `${day(row.start, utc)} · ${time(row.start, utc)}` : "Time unavailable"}</time>
          </button>)}
          {!meeting.sessions.length && <span className="muted">Schedule unavailable</span>}
        </div>
        {session && <div className="event-actions">
          <div className="action-line">
            <button onClick={onResults}>Results <ArrowUpRight size={13} /></button>
            {session.replay || session.radio ? <button className="primary" onClick={onReplay}><Play size={13} /> {session.replay ? "Replay" : "Team radio"}</button>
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
          {!local && data.archive && <div className="action-line"><button onClick={onWeather}>Weekend weather</button></div>}
        </div>}
      </aside>
      {!local && <aside className="weekend-details panel" aria-label="Weekend results and qualifying prediction">
        <h3>{session ? `${sessionName(session.name)} results` : "Session results"}</h3>
        <div className="weekend-table">
          {session?.results.length ? <ol className="weekend-results">
            {[...session.results].sort((a, b) => (a.position ?? Infinity) - (b.position ?? Infinity)).map(row =>
              <li key={row.driver_number}><span className="result-position">{row.position ?? "–"}</span>
                <DriverName data={data} number={row.driver_number} session={session} showTeam /></li>)}
          </ol> : <p className="muted">{session?.end && Date.parse(session.end) > Date.now() ? "Results pending." : "Results unavailable."}</p>}
        </div>
        <h3>{predictionSession ? `${sessionName(predictionSession.name)} prediction` : "Qualifying prediction"}</h3>
        <Prediction key={predictionSession?.key} session={predictionSession} teamColors={data.teams} revision={revision}
          showcase={data.showcase?.qualifying === predictionSession?.key} compact />
        <button onClick={onPrediction}>Prediction details <ArrowUpRight size={13} /></button>
        <p className="project-source">OpenF1 timing and classification with forecasts from Open-Meteo. <a href={`${repository}#project-goal`}>About the pipeline</a></p>
      </aside>}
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
