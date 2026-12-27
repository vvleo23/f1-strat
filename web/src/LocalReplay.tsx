import { useEffect, useRef, useState } from "react";
import { Empty } from "./Analysis";
import type { JobAction, Meeting, Season, Session } from "./data";
import { local, request, time } from "./data";
import { Replay } from "./Replay";
import { TeamName } from "./TeamMark";

type Clip = { key: string; driver: number; name: string; team: string | null; time: string; audio: boolean; transcript: string | null; sourceUrl?: string | null };

function Archive({ session, teamColors, focus, utc, revision }: {
  session: Session; teamColors: Season["teams"]; focus: number | undefined; utc: boolean; revision: number;
}) {
  const [clips, setClips] = useState<Clip[]>([]);
  const [status, setStatus] = useState("Loading archived clips…");
  const [scope, setScope] = useState("All drivers");
  const [selected, setSelected] = useState("");
  const [part, setPart] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    request<{ clips: Clip[] }>(`radio/${session.key}`, { signal: controller.signal }).then(data => {
      setClips(data.clips);
      setStatus("No radio recordings are available for this session.");
    }).catch(error => { if (!controller.signal.aborted) setStatus(error.message); });
    return () => controller.abort();
  }, [session.key, revision]);
  const team = focus === undefined ? null : session.roster[focus]?.team_name;
  const visible = clips.filter(clip => scope === "All drivers" || clip.driver === focus
    || (scope === "Driver and team" && team && clip.team === team));
  const clip = visible.find(item => item.key === selected) ?? visible[0];
  const audioSource = clip?.audio
    ? local ? `/api/radio/${session.key}/${clip.key}` : `${import.meta.env.BASE_URL}data/radio/${session.key}/${clip.key}.mp3`
    : clip?.sourceUrl;
  const parts = clip?.transcript?.match(/.{1,550}(?:\s|$)|.{1,550}/gs) ?? [];
  const page = Math.min(part, Math.max(0, parts.length - 1));
  return <>
    <div className="view-toolbar">
      {focus !== undefined && <label>Filter<select value={scope} onChange={event => { setScope(event.target.value); setPart(0); }}>
        <option>All drivers</option><option>Driver and team</option><option>Driver only</option>
      </select></label>}
      {clip && <label>Clip<select value={clip.key} onChange={event => { setSelected(event.target.value); setPart(0); }}>
        {visible.map(item => <option value={item.key} key={item.key}>{item.name} · {time(item.time, utc)}</option>)}
      </select></label>}
    </div>
    {!clip ? <Empty text={clips.length ? "No clips match this filter." : status} /> :
      <div className="radio-archive-detail">
        {clip.team && <TeamName name={clip.team} color={teamColors[clip.team]} />}
        {audioSource ? <audio controls preload="none" key={audioSource} src={audioSource} />
          : <p>Audio is unavailable for this clip.</p>}
        <h3>Automatic transcript</h3><p>{parts[page] ?? "No transcript available."}</p>
        {parts.length > 1 && <div className="view-toolbar">
          <button disabled={page === 0} onClick={() => setPart(page - 1)}>Previous part</button>
          <span>{page + 1} / {parts.length}</span>
          <button disabled={page === parts.length - 1} onClick={() => setPart(page + 1)}>Next part</button>
        </div>}
      </div>}
  </>;
}

export function LocalReplay({ data, meeting, session, utc, busy, revision, onJob }: {
  data: Season; meeting?: Meeting; session?: Session; utc: boolean; busy: boolean; revision: number;
  onJob?: (action: JobAction, focus?: number) => void;
}) {
  const [tab, setTab] = useState(!session?.replay && session?.radio ? "Post-session radio" : "Re-Live");
  const [focus, setFocus] = useState<number>();
  const [end, setEnd] = useState(false);
  const frame = useRef<HTMLIFrameElement>(null);
  useEffect(() => {
    const handle = (event: MessageEvent) => {
      if (event.origin === window.location.origin && event.source === frame.current?.contentWindow
        && event.data?.type === "f1-relive" && event.data.action === "radio_archive") {
        setEnd(true);
        setTab("Post-session radio");
      }
    };
    window.addEventListener("message", handle);
    return () => window.removeEventListener("message", handle);
  }, []);
  if (!meeting || !session) return <Empty text="Select a recorded session from the schedule." />;
  const drivers = Object.values(session.roster).filter(driver => driver.driver_number != null);
  const url = new URLSearchParams({ season: String(data.season), meeting: String(meeting.key), session: String(session.key), revision: String(revision) });
  if (focus !== undefined) url.set("focus", String(focus));
  if (end) url.set("end", "1");
  const isRace = session.name.toLowerCase() === "race";
  return <>
    <div className="view-toolbar">
      <div className="segments">
        {["Re-Live", "Recorded timing", "Post-session radio"].map(item =>
          <button key={item} aria-pressed={tab === item} onClick={() => setTab(item)}>{item}</button>)}
      </div>
      <label>Focus driver<select aria-label="Focus driver" value={focus ?? ""} onChange={event => {
        setFocus(event.target.value ? Number(event.target.value) : undefined);
        setEnd(false);
      }}><option value="">All drivers</option>
        {drivers.map(driver => <option key={driver.driver_number} value={driver.driver_number}>{driver.full_name ?? driver.name_acronym}</option>)}
      </select></label>
      {local && isRace && <button title="Choose a focus driver to calculate or load the saved strategy" disabled={busy || !session.canLoad || focus === undefined}
        onClick={() => onJob?.("race_strategy", focus)}>Calculate race strategy</button>}
      {local && tab === "Post-session radio" && <button disabled={busy || !session.canLoad} onClick={() => onJob?.("team_radio")}>Download team radio</button>}
      {local && !session.replay && <button disabled={busy || !session.canLoad} onClick={() => onJob?.("replay")}>Download replay data</button>}
    </div>
    {tab === "Post-session radio" && (local || session.radio
      ? <Archive session={session} teamColors={data.teams} focus={focus} utc={utc} revision={revision} />
      : <Empty text="No radio recordings are available for this session." />)}
    {tab === "Recorded timing" && <Replay session={session} utc={utc} />}
    {tab === "Re-Live" && (session.replay
      ? <iframe ref={frame} title="Re-Live dashboard" className="relive-frame"
        src={local ? `/api/re-live?${url}` : `${import.meta.env.BASE_URL}data/re-live/${session.key}.html?${url}`} />
      : <Empty text={local ? "Download replay data to view historical timing and weather." : "Replay is unavailable for this session."} />)}
  </>;
}
