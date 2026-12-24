import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Activity, ArrowDownToLine, BarChart3, CircleHelp, Flag, Globe2, GitCompareArrows,
  Layers3, PlayCircle, RefreshCw, Timer, Trophy, Users, X, CloudSun, Gauge, ListChecks,
} from "lucide-react";
import { DriverStats, Empty, HeadToHead, PitStops, Results, Standings } from "./Analysis";
import { currentMeeting, currentSession, local, request } from "./data";
import type { Job, JobAction, Meeting, Season, Session } from "./data";
import { Replay } from "./Replay";
import { Activity as PipelineActivity, F15, Prediction, Weather } from "./LocalAnalysis";
import { LocalReplay } from "./LocalReplay";
import { Schedule } from "./Schedule";
import "./style.css";

const pages = [
  { route: "schedule", title: "Schedule", icon: Globe2 },
  { route: "results", title: "Results", icon: Flag },
  { route: "driver-standings", title: "Driver standings", icon: Trophy },
  { route: "constructor-standings", title: "Constructor standings", icon: Layers3 },
  { route: "driver-stats", title: "Driver stats", icon: Users },
  { route: "head-to-head", title: "Head-to-head", icon: GitCompareArrows },
  { route: "pit-stops", title: "Pit stops", icon: Timer },
  { route: "replay", title: "Replay", icon: PlayCircle },
  { route: "weather", title: "Weekend weather", icon: CloudSun },
  { route: "prediction", title: "Qualifying prediction", icon: Gauge },
  { route: "f1-5", title: "F1.5 results", icon: Trophy },
  { route: "activity", title: "Pipeline activity", icon: ListChecks },
] as const;
const repository = import.meta.env.VITE_REPOSITORY_URL || "https://github.com/vvleo23/f1-strat";
type Route = typeof pages[number]["route"];
type Location = { route: Route; season?: number; meeting?: number; session?: number };

function readLocation(): Location {
  const [route, query] = window.location.hash.slice(1).split("?");
  const params = new URLSearchParams(query);
  return {
    route: pages.find(page => page.route === route)?.route ?? "schedule",
    season: Number(params.get("season")) || undefined,
    meeting: Number(params.get("meeting")) || undefined,
    session: Number(params.get("session")) || undefined,
  };
}

function href(value: Location) {
  const params = new URLSearchParams();
  if (value.season) params.set("season", String(value.season));
  if (value.meeting) params.set("meeting", String(value.meeting));
  if (value.session) params.set("session", String(value.session));
  return `#${value.route}${params.size ? `?${params}` : ""}`;
}

function App() {
  const [location, setLocation] = useState(readLocation);
  const [seasons, setSeasons] = useState<number[]>([]);
  const [activeSeason, setActiveSeason] = useState<number>();
  const [pendingSeasons, setPendingSeasons] = useState<number[]>([]);
  const [data, setData] = useState<Season>();
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  const [utc, setUtc] = useState(false);
  const [help, setHelp] = useState(false);
  const [job, setJob] = useState<Job>();
  const [jobMessage, setJobMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirmation, setConfirmation] = useState<"reload" | null>(null);
  const year = location.season && seasons.includes(location.season) ? location.season : activeSeason ?? seasons[0];
  const pending = year !== undefined && pendingSeasons.includes(year);
  const route = location.route;
  const title = pages.find(page => page.route === route)!.title;
  useEffect(() => {
    const change = () => setLocation(readLocation());
    window.addEventListener("hashchange", change);
    return () => window.removeEventListener("hashchange", change);
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    request<{ version: 1; seasons: number[]; activeSeason?: number; pendingSeasons?: number[] }>("index", { signal: controller.signal }).then(result => {
      setSeasons(result.seasons);
      setActiveSeason(result.activeSeason);
      setPendingSeasons(result.pendingSeasons ?? []);
      if (!result.seasons.length) setError("No validated seasons are available.");
    }).catch(reason => { if (!controller.signal.aborted) setError(reason.message); });
    return () => controller.abort();
  }, [reload]);
  useEffect(() => {
    if (!year || pending) return;
    const controller = new AbortController();
    setError("");
    request<Season>(`season/${year}`, { signal: controller.signal }).then(setData).catch(reason => {
      if (!controller.signal.aborted) setError(reason.message);
    });
    return () => controller.abort();
  }, [year, reload, pending]);
  const snapshot = data?.season === year ? data : undefined;
  const current = currentMeeting(snapshot?.meetings ?? []);
  const meeting = snapshot?.meetings.find(row => row.key === location.meeting) ?? current;
  const session = meeting?.sessions.find(row => row.key === location.session) ?? (meeting ? currentSession(meeting) : undefined);
  const context = { season: year, meeting: meeting?.key, session: session?.key };
  const go = (value: Location) => { window.location.hash = href(value); };
  const onMeeting = (selected: Meeting) => go({ route, season: year, meeting: selected.key, session: currentSession(selected)?.key });
  const onSession = (selected: Session) => go({ route, ...context, session: selected.key });
  const openReplay = () => go({ route: "replay", ...context });
  const nextReplay = snapshot?.meetings.flatMap(row => row.sessions.filter(item => item.replay || item.radio).map(item => ({ meeting: row.key, session: item }))) ?? [];
  const navigation = pages;
  const replayChoice = session?.replay || session?.radio ? session : location.session ? session : nextReplay[0]?.session;
  const replayMeeting = replayChoice && meeting?.sessions.includes(replayChoice) ? meeting
    : snapshot?.meetings.find(row => replayChoice && row.sessions.includes(replayChoice));
  const qualifyingSessions = meeting?.sessions.filter(row => /qualifying|shootout/i.test(row.name)) ?? [];
  const predictionSession = qualifyingSessions.find(row => row.key === session?.key)
    ?? qualifyingSessions.find(row => row.name.toLowerCase() === "qualifying") ?? qualifyingSessions[0];

  async function submit(action: JobAction, focus?: number, target = session, weekend = meeting) {
    if (!year || !weekend || busy) return;
    setBusy(true);
    setJob(undefined);
    setJobMessage("Submitting data job…");
    try {
      const result = await request<Job>("jobs", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ season: year, meeting: weekend.key, session: target?.key, action, focus }),
      });
      setJob(result);
    } catch (reason) {
      setJob(undefined);
      setJobMessage(reason instanceof Error ? reason.message : "The job could not be submitted.");
      setBusy(false);
    }
  }
  useEffect(() => {
    if (!job || !busy) return;
    const controller = new AbortController();
    let timer: number;
    let failures = 0;
    let attempts = 0;
    async function poll() {
      attempts++;
      try {
        const status = await request<Job>(`jobs/${job!.job_id}`, { signal: controller.signal });
        failures = 0;
        const label = status.status.charAt(0).toUpperCase() + status.status.slice(1);
        setJobMessage(status.error ? `${label} · ${status.error}` : `Data job · ${label}`);
        if (!["queued", "running"].includes(status.status)) {
          setBusy(false);
          setReload(revision => revision + 1);
          return;
        }
      } catch {
        if (controller.signal.aborted) return;
        failures++;
      }
      if (failures >= 5 || attempts >= 450) {
        setJobMessage("The latest job status is unavailable. Use Refresh data to reread the local snapshots.");
        setBusy(false);
        return;
      }
      timer = window.setTimeout(poll, 2000);
    }
    timer = window.setTimeout(poll, 1600);
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [job, busy]);

  return <div className={`app${local ? " local-app" : ""}`}>
    <aside className="sidebar">
      <a className="brand" href={href({ route: "schedule", season: year })}><span className="brand-mark"><Activity size={21} strokeWidth={2.7} /></span><span>F1 <b>STRAT</b></span></a>
      <nav aria-label="Dashboard">
        {navigation.map(page => <a key={page.route} href={href({ route: page.route, ...context,
          ...(page.route === "replay" && !session?.replay && nextReplay.length ? { meeting: nextReplay[0].meeting, session: nextReplay[0].session.key } : {}),
        })} aria-current={route === page.route ? "page" : undefined} title={page.title}><page.icon size={17} /><span>{page.title}</span></a>)}
      </nav>
      <div className="sidebar-bottom">
        <button className="sidebar-help" onClick={() => setHelp(true)}><CircleHelp size={17} /><span>{local ? "Dashboard help" : "Run locally"}</span></button>
        <div className="mode"><i className="data-dot available" /><span>{local ? "Local dashboard" : "Public dashboard"}</span></div>
      </div>
    </aside>
    <main>
      <header className="topbar">
        <div className="breadcrumb"><BarChart3 size={15} /> <span>Dashboard</span><i /> <strong>{title}</strong></div>
        <div className="top-actions">
          {snapshot && <span className="snapshot-label" title={`Snapshot built ${new Date(snapshot.asOf).toLocaleString("en-GB")}`}>
            <i className={`data-dot ${snapshot.demo ? "partial" : "available"}`} />{snapshot.demo ? "Demo data" : snapshot.archive?.live ? "Season snapshot" : snapshot.archive ? "Season archive" : "Local snapshot"}
          </span>}
          {local && <button className="icon-button" aria-label="Refresh data" title="Refresh data" onClick={() => setReload(value => value + 1)}><RefreshCw size={15} /></button>}
          <button aria-pressed={utc} className="timezone" onClick={() => setUtc(value => !value)}>{utc ? "UTC" : "Local time"}</button>
          <select aria-label="Season" value={year ?? ""} onChange={event => go({ route, season: Number(event.target.value) })}>
            {!year && <option value="">Season</option>}{seasons.map(season => <option key={season}>{season}</option>)}
          </select>
        </div>
      </header>
      {!snapshot && <Empty text={pending ? "Calendar not yet available." : error || "Loading the season snapshot…"} />}
      {snapshot && route === "schedule" && (meeting && current
        ? <Schedule data={snapshot} meeting={meeting} current={current} session={session} utc={utc} repository={repository}
          predictionSession={predictionSession} revision={reload}
          onMeeting={onMeeting} onSession={onSession} onResults={() => go({ route: "results", ...context })}
          onReplay={openReplay} busy={busy} onLocal={() => setHelp(true)}
          onWeather={() => go({ route: "weather", ...context })} onPrediction={() => go({ route: "prediction", ...context })}
          onJob={action => action === "reload" ? setConfirmation(action) : void submit(action)} />
        : <Empty text="No weekends are available for this season." />)}
      {snapshot && route !== "schedule" && <section className="analysis">
        <div className="page-title"><h1>{title}</h1>{route === "replay" && nextReplay.length > 0 && <label>Recorded session
          <select value={replayChoice?.key ?? ""} onChange={event => {
            const choice = nextReplay.find(row => row.session.key === Number(event.target.value));
            if (choice) go({ route, season: year, meeting: choice.meeting, session: choice.session.key });
          }}><option value="" hidden>Select session</option>{nextReplay.map(row => <option value={row.session.key} key={row.session.key}>
            {snapshot.meetings.find(item => item.key === row.meeting)?.name} · {row.session.name}
          </option>)}</select></label>}
          {(route === "weather" || route === "prediction") && <label>Weekend<select value={meeting?.key ?? ""} onChange={event => {
            const choice = snapshot.meetings.find(row => row.key === Number(event.target.value));
            if (choice) onMeeting(choice);
          }}>{snapshot.meetings.map(row => <option key={row.key} value={row.key}>{row.name}</option>)}</select></label>}
        </div>
        <div className="analysis-panel panel" key={`${year}:${route}`}>
          {route === "results" && <Results data={snapshot} meeting={meeting} session={session} utc={utc} onMeeting={onMeeting} onSession={onSession} />}
          {route === "driver-standings" && <Standings data={snapshot} drivers />}
          {route === "constructor-standings" && <Standings data={snapshot} drivers={false} />}
          {route === "driver-stats" && <DriverStats data={snapshot} />}
          {route === "head-to-head" && <HeadToHead data={snapshot} />}
          {route === "pit-stops" && <PitStops data={snapshot} />}
          {route === "replay" && (local || replayChoice?.replayFormat === "gzip" || replayChoice?.radio || (snapshot.showcase && snapshot.showcase.race === replayChoice?.key)
            ? <LocalReplay key={replayChoice?.key} data={snapshot}
            meeting={replayMeeting ?? meeting} session={replayChoice ?? session} utc={utc} busy={busy} revision={reload}
            onJob={(action, focus) => void submit(action, focus, replayChoice ?? session, replayMeeting ?? meeting)} />
            : <Replay key={replayChoice?.key} session={replayChoice} utc={utc} />)}
          {route === "weather" && (local || snapshot.archive
            ? <Weather key={meeting?.key} season={snapshot.season} meeting={meeting} revision={reload} utc={utc} />
            : <Empty text="Weekend weather is unavailable in this demo." />)}
          {route === "prediction" && <>
            <div className="view-toolbar"><label>Session<select value={predictionSession?.key ?? ""} onChange={event => {
              const choice = qualifyingSessions.find(row => row.key === Number(event.target.value));
              if (choice) onSession(choice);
            }}>{qualifyingSessions.map(row => <option value={row.key} key={row.key}>{row.name}</option>)}</select></label></div>
            <Prediction key={predictionSession?.key} session={predictionSession} busy={busy} revision={reload}
              showcase={snapshot.showcase?.qualifying === predictionSession?.key}
              onCalculate={() => void submit("qualifying_prediction", undefined, predictionSession)} />
          </>}
          {route === "f1-5" && (local || snapshot.archive ? <F15 season={snapshot} /> : <Empty text="F1.5 is unavailable in this demo." />)}
          {route === "activity" && <PipelineActivity season={snapshot.season} utc={utc} />}
        </div>
      </section>}
      {(jobMessage || (snapshot && error)) && <div className="notice panel" role="status">{error || jobMessage}
        {!busy && <button className="icon-button" aria-label="Dismiss status" onClick={() => { setJobMessage(""); setError(""); }}><X size={15} /></button>}</div>}
    </main>
    {(help || confirmation) && <dialog open className="dialog panel" aria-labelledby="dialog-title">
      <h2 id="dialog-title">{confirmation ? "Reload session data?" : local ? "Dashboard help" : "Run the local dashboard"}</h2>
      <p>{confirmation ? "This submits a fresh download for the selected session." : local
        ? "Use the schedule to select a weekend and session. The data service handles downloads and the dashboard reads the resulting snapshots."
        : "Run the local version to load sessions and replay the recorded data available on your machine."}</p>
      <div>
        <button onClick={() => { setHelp(false); setConfirmation(null); }}>{confirmation ? "Cancel" : "Close"}</button>
        {confirmation && <button className="primary" onClick={() => { setConfirmation(null); void submit("reload"); }}>Reload session</button>}
        {help && !local && <a className="button primary" href={`${repository}#dashboard`}><ArrowDownToLine size={16} /> Setup on GitHub</a>}
      </div>
    </dialog>}
  </div>;
}

createRoot(document.getElementById("root")!).render(<App />);
