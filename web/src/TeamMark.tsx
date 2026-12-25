import type { CSSProperties } from "react";

const teams = [
  { names: /aston martin/i, short: "AM", asset: "aston-martin.png" },
  { names: /racing bulls|alphatauri|toro rosso/i, short: "RB" },
  { names: /red bull/i, short: "RBR" },
  { names: /ferrari/i, short: "FER" },
  { names: /mclaren/i, short: "MCL", asset: "mclaren.svg" },
  { names: /haas/i, short: "HAA", asset: "haas.svg" },
  { names: /mercedes/i, short: "MER", asset: "mercedes.svg", light: true },
  { names: /audi/i, short: "AUD", asset: "audi.svg", light: true },
  { names: /alpine/i, short: "ALP", asset: "alpine.svg", light: true },
  { names: /cadillac/i, short: "CAD", asset: "cadillac.svg" },
  { names: /williams/i, short: "WIL", asset: "williams.png", light: true },
];

export function TeamMark({ name, color, decorative = false }: { name: string; color?: string; decorative?: boolean }) {
  const team = teams.find(mark => mark.names.test(name));
  const short = team?.short ?? name.slice(0, 3).toUpperCase();
  return <span className="team-mark" role={decorative ? undefined : "img"} aria-label={decorative ? undefined : name}
    aria-hidden={decorative || undefined} title={decorative ? undefined : name} style={{ "--team-color": color } as CSSProperties}>
    <span className="team-initials">{short}</span>
    {team?.asset && <img className={team.light ? "team-mark-light" : undefined} alt=""
      src={`${import.meta.env.BASE_URL}teams/${team.asset}`} onError={event => { event.currentTarget.hidden = true; }} />}
  </span>;
}
