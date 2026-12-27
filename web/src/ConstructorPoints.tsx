import { useId, useRef } from "react";
import type { DriverContribution } from "./championshipStandings";
import { dash } from "./data";
import { TeamName } from "./TeamMark";

const colors = ["#78b3f5", "#e9ad67", "#77d2b2", "#b99ae9", "#ec92a1", "#b0c978"];
const color = (index: number) => colors[index % colors.length];
const percentage = new Intl.NumberFormat("en", { style: "percent", maximumFractionDigits: 1 });
const pointsFormat = new Intl.NumberFormat("en", { maximumFractionDigits: 2 });

export function ConstructorPoints({ team, teamColor, drivers, official, partial }: {
  team: string; teamColor?: string; drivers: Map<number, DriverContribution>; official: number | null; partial: boolean;
}) {
  const id = useId();
  const trigger = useRef<HTMLButtonElement>(null);
  const popup = useRef<HTMLDivElement>(null);
  const hovered = useRef(false);
  const rows = [...drivers.values()].sort((a, b) => b.points - a.points || a.number - b.number);
  const total = rows.reduce((sum, row) => sum + row.points, 0);

  function positionPopup() {
    const anchor = trigger.current?.getBoundingClientRect();
    const panel = popup.current;
    if (!anchor || !panel?.matches(":popover-open")) {
      hovered.current = false;
      return;
    }
    const { offsetWidth: width, offsetHeight: height } = panel;
    const beside = anchor.left >= width + 8;
    const below = anchor.bottom + height <= window.innerHeight - 8;
    const left = beside ? anchor.left - width : anchor.left;
    const top = beside ? anchor.top : below ? anchor.bottom : anchor.top - height;
    panel.style.left = `${Math.max(8, Math.min(left, window.innerWidth - width - 8))}px`;
    panel.style.top = `${Math.max(8, Math.min(top, window.innerHeight - height - 8))}px`;
  }

  return <div className="constructor-points" onPointerEnter={event => {
    if (event.pointerType === "mouse" && popup.current && !popup.current.matches(":popover-open")) {
      hovered.current = true;
      popup.current.showPopover();
      positionPopup();
    }
  }} onPointerLeave={() => {
    if (hovered.current) popup.current?.hidePopover();
  }}>
    <button ref={trigger} className="constructor-points-button" popoverTarget={id} aria-label={`Driver points for ${team}`}>
      <span className="constructor-points-track" aria-hidden="true">{total > 0 && rows.map((row, index) => row.points > 0 &&
        <i key={row.number} style={{ width: `${row.points / total * 100}%`, backgroundColor: color(index) }} />)}</span>
    </button>
    <div ref={popup} id={id} popover="auto" className="constructor-points-popup" onToggle={positionPopup}>
      <h3><TeamName name={team} color={teamColor} /></h3>
      <p>{pointsFormat.format(total)} recorded driver points{partial ? " · Partial results" : ""}</p>
      {official !== null && Math.abs(official - total) > 0.000001 &&
        <p>{pointsFormat.format(official)} championship points</p>}
      <ul>{rows.map((row, index) => <li key={row.number}>
        <i style={{ backgroundColor: color(index) }} />
        <span>{row.name ? `${row.name} #${row.number}` : `#${row.number}`}</span>
        <strong>{pointsFormat.format(row.points)} pts</strong>
        <span>{total ? percentage.format(row.points / total) : dash}</span>
      </li>)}</ul>
    </div>
  </div>;
}
