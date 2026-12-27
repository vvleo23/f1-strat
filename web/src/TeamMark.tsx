import type { CSSProperties } from "react";

const teams = [
  { names: /aston martin/i, short: "AM", asset: "astonmartin.webp" },
  { names: /racing bulls|alpha\s?tauri|toro\s?rosso|visa cash app|\bvcarb\b|^rb$/i, short: "RB", asset: "racingbulls.webp" },
  { names: /red bull|^rbr$/i, short: "RBR", asset: "redbullracing.webp" },
  { names: /ferrari/i, short: "FER", asset: "ferrari.webp" },
  { names: /mclaren/i, short: "MCL", asset: "mclaren.svg" },
  { names: /haas/i, short: "HAA", asset: "haas.svg" },
  { names: /mercedes/i, short: "MER", asset: "mercedes.svg", light: true },
  { names: /audi/i, short: "AUD", asset: "audi.svg", light: true },
  { names: /sauber|^stake$|^kick$/i, short: "SAU", asset: "sauber.webp" },
  { names: /alpine/i, short: "ALP", asset: "alpine.webp" },
  { names: /cadillac/i, short: "CAD", asset: "cadillac.webp" },
  { names: /williams/i, short: "WIL", asset: "williams.webp" },
];

export function TeamMark({ name, color, decorative = false }: { name: string; color?: string; decorative?: boolean }) {
  const team = teams.find(mark => mark.names.test(name));
  const short = team?.short ?? name.slice(0, 3).toUpperCase();
  return <span className="team-mark" role={decorative ? undefined : "img"} aria-label={decorative ? undefined : name}
    aria-hidden={decorative || undefined} title={decorative ? undefined : name} style={{ "--team-color": color } as CSSProperties}>
    <span className="team-initials">{short}</span>
    {team?.asset && <img key={team.asset} className={team.light ? "team-mark-light" : undefined} alt=""
      src={`${import.meta.env.BASE_URL}teams/${team.asset}`} onError={event => { event.currentTarget.hidden = true; }} />}
  </span>;
}

export function TeamName({ name, color }: { name: string; color?: string }) {
  return <span className="competitor"><TeamMark name={name} color={color} decorative />{name}</span>;
}
