# AI assistance: Anthropic Claude
# Scope: Counting Sprint Qualifying as qualifying in the teammate comparison.
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

import pandas as pd

from f1_pipeline.sources.wikidata import load_reviewed_circuits, meeting_host, reviewed_host_matches

PROJECT_ROOT = Path(__file__).resolve().parents[3]
CURATED_DIR = PROJECT_ROOT / "data" / "curated"
MANIFEST_DIR = CURATED_DIR / "manifests"
DEMO_MANIFEST_DIR = PROJECT_ROOT / "demo_data" / "curated" / "manifests"
MASTER_TABLES = frozenset(
    {"season", "meeting", "session", "country", "circuit", "driver", "team"}
)
READABLE_STATUSES = frozenset({"available", "stale", "partial"})


class DashboardDataError(RuntimeError):
    pass


@dataclass(frozen=True)
class SeasonCatalog:
    season: int
    meetings: pd.DataFrame
    sessions: pd.DataFrame
    countries: pd.DataFrame
    circuits: pd.DataFrame
    drivers: pd.DataFrame
    teams: pd.DataFrame
    manifest_path: Path


@dataclass(frozen=True)
class F15SeasonData:
    sessions: pd.DataFrame
    results: pd.DataFrame


@dataclass(frozen=True)
class SessionBundle:
    session_key: int
    status: str
    frames: dict[str, pd.DataFrame]
    manifest: dict[str, Any]
    manifest_path: Path
    missing: tuple[str, ...]


@dataclass(frozen=True)
class SessionDataState:
    session_key: int
    status: str
    endpoints: frozenset[str]
    raw_endpoints: frozenset[str]
    raw_endpoint_sets: tuple[frozenset[str], ...]
    manifest_path: Path | None

    @property
    def loaded(self) -> bool:
        return bool(self.endpoints)


@dataclass(frozen=True)
class QualifyingPrediction:
    rows: pd.DataFrame
    snapshot: dict[str, Any]
    manifest_path: Path


@dataclass(frozen=True)
class RaceStrategy:
    recommendations: pd.DataFrame
    evaluations: pd.DataFrame
    snapshot: dict[str, Any]
    manifest_path: Path


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _project_path(value: str | Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else PROJECT_ROOT / path


def _load_json(path: Path) -> dict[str, Any]:
    try:
        with path.open(encoding="utf-8") as stream:
            payload = json.load(stream)
    except (OSError, json.JSONDecodeError) as exc:
        raise DashboardDataError(f"Could not read manifest {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise DashboardDataError(f"Manifest {path} does not contain an object.")
    return payload


def _read_verified_parquet(path_value: str, expected_hash: str | None = None) -> pd.DataFrame:
    path = _project_path(path_value)
    if not path.is_file():
        raise DashboardDataError(f"Referenced data file is missing: {path}")
    if expected_hash and _sha256(path) != expected_hash:
        raise DashboardDataError(f"Referenced data file failed its hash check: {path}")
    try:
        return pd.read_parquet(path)
    except (OSError, ValueError) as exc:
        raise DashboardDataError(f"Could not read data file {path}: {exc}") from exc


def _manifest_dirs(manifest_dir: Path | None) -> tuple[Path, ...]:
    return (manifest_dir,) if manifest_dir is not None else (MANIFEST_DIR, DEMO_MANIFEST_DIR)


def _season_manifest_dir(season: int, manifest_dir: Path | None) -> Path:
    for candidate in _manifest_dirs(manifest_dir):
        path = candidate / f"master_data_{season}.json"
        if not path.is_file():
            continue
        try:
            manifest = _load_json(path)
        except DashboardDataError:
            continue
        if manifest.get("validation", {}).get("status") == "valid":
            return candidate
    return MANIFEST_DIR if manifest_dir is None else manifest_dir


def available_seasons(manifest_dir: Path | None = None) -> tuple[int, ...]:
    seasons: set[int] = set()
    for directory in _manifest_dirs(manifest_dir):
        for path in directory.glob("master_data_*.json"):
            try:
                payload = _load_json(path)
                season = int(payload["season"])
                if payload.get("validation", {}).get("status") == "valid":
                    seasons.add(season)
            except (DashboardDataError, KeyError, TypeError, ValueError):
                continue
    return tuple(sorted(seasons, reverse=True))


def load_master_table(
        season: int,
        table: str,
        *,
        manifest_dir: Path | None = None,
) -> pd.DataFrame:
    if table not in MASTER_TABLES:
        raise DashboardDataError(f"Unsupported master table: {table}")
    manifest_dir = _season_manifest_dir(season, manifest_dir)
    manifest_path = manifest_dir / f"master_data_{season}.json"
    manifest = _load_json(manifest_path)
    if manifest.get("validation", {}).get("status") != "valid":
        raise DashboardDataError(f"Master data for {season} is not valid.")
    table_info = manifest.get("tables", {}).get(table)
    if not isinstance(table_info, dict) or not table_info.get("path"):
        raise DashboardDataError(f"Master data for {season} has no {table} table.")
    expected_hash = table_info.get("sha256")
    frame = _read_verified_parquet(
        str(table_info["path"]),
        str(expected_hash) if expected_hash else None,
    )
    expected_rows = table_info.get("row_count")
    if expected_rows is not None and len(frame) != int(str(expected_rows)):
        raise DashboardDataError(
            f"Master table {table} has {len(frame)} rows; expected {expected_rows}."
        )
    return frame


def load_season_catalog(
        season: int,
        *,
        manifest_dir: Path | None = None,
) -> SeasonCatalog:
    manifest_dir = _season_manifest_dir(season, manifest_dir)
    manifest_path = manifest_dir / f"master_data_{season}.json"
    return SeasonCatalog(
        season=season,
        meetings=load_master_table(season, "meeting", manifest_dir=manifest_dir),
        sessions=load_master_table(season, "session", manifest_dir=manifest_dir),
        countries=load_master_table(season, "country", manifest_dir=manifest_dir),
        circuits=load_master_table(season, "circuit", manifest_dir=manifest_dir),
        drivers=load_master_table(season, "driver", manifest_dir=manifest_dir),
        teams=load_master_table(season, "team", manifest_dir=manifest_dir),
        manifest_path=manifest_path,
    )


def load_session_data_states(
        session_keys: Iterable[int],
        *,
        manifest_dir: Path | None = None,
) -> dict[int, SessionDataState]:
    requested = {int(value) for value in session_keys}
    states = {
        session_key: SessionDataState(
            session_key=session_key,
            status="not_loaded",
            endpoints=frozenset(),
            raw_endpoints=frozenset(),
            raw_endpoint_sets=(),
            manifest_path=None,
        )
        for session_key in requested
    }
    remaining = set(requested)
    for directory in _manifest_dirs(manifest_dir):
        candidates: dict[int, list[tuple[pd.Timestamp, dict[str, Any], Path]]] = {}
        session_dir = directory / "openf1_sessions"
        for path in session_dir.glob("session_*_*.json"):
            try:
                manifest = _load_json(path)
                session_key = int(manifest.get("session_key"))
            except (DashboardDataError, TypeError, ValueError):
                continue
            if session_key not in remaining or manifest.get("status") not in READABLE_STATUSES:
                continue
            candidates.setdefault(session_key, []).append(
                (_manifest_timestamp(manifest, path), manifest, path)
            )
        for session_key, choices in candidates.items():
            _, latest_manifest, latest_path = max(
                choices, key=lambda item: (item[0], item[2].name)
            )
            endpoints: set[str] = set()
            raw_endpoints: set[str] = set()
            raw_endpoint_sets: list[frozenset[str]] = []
            for _, manifest, _ in choices:
                manifest_raw_endpoints: set[str] = set()
                for name, result in manifest.get("endpoints", {}).items():
                    if (
                            not isinstance(result, dict)
                            or result.get("status") not in READABLE_STATUSES
                    ):
                        continue
                    silver_path = result.get("silver_path")
                    raw_path = result.get("raw_path")
                    if silver_path and _project_path(str(silver_path)).is_file():
                        endpoints.add(str(name))
                    if raw_path and _project_path(str(raw_path)).is_file():
                        endpoints.add(str(name))
                        raw_endpoints.add(str(name))
                        manifest_raw_endpoints.add(str(name))
                if manifest_raw_endpoints:
                    raw_endpoint_sets.append(frozenset(manifest_raw_endpoints))
            if endpoints:
                states[session_key] = SessionDataState(
                    session_key=session_key,
                    status=str(latest_manifest["status"]),
                    endpoints=frozenset(endpoints),
                    raw_endpoints=frozenset(raw_endpoints),
                    raw_endpoint_sets=tuple(raw_endpoint_sets),
                    manifest_path=latest_path,
                )
                remaining.remove(session_key)
    return states


def source_session_key(session_id: Any) -> int:
    try:
        return int(str(session_id).rsplit(":", 1)[-1])
    except (TypeError, ValueError) as exc:
        raise DashboardDataError(f"Invalid OpenF1 session ID: {session_id!r}") from exc


def source_meeting_key(meeting_id: Any) -> int:
    try:
        return int(str(meeting_id).rsplit(":", 1)[-1])
    except (TypeError, ValueError) as exc:
        raise DashboardDataError(f"Invalid OpenF1 meeting ID: {meeting_id!r}") from exc


def _manifest_timestamp(manifest: dict[str, Any], path: Path) -> pd.Timestamp:
    values = [
        str(result["retrieved_at"]) for result in manifest.get("endpoints", {}).values()
        if isinstance(result, dict) and result.get("retrieved_at")
    ]
    retrieved = pd.to_datetime(values, format="mixed", utc=True, errors="coerce").max()
    if pd.notna(retrieved):
        return retrieved
    return pd.Timestamp(path.stat().st_mtime, unit="s", tz="UTC")


def select_session_manifest(
        session_key: int,
        required_endpoints: Iterable[str],
        *,
        manifest_dir: Path | None = None,
) -> tuple[dict[str, Any], Path]:
    required = tuple(dict.fromkeys(required_endpoints))
    for directory in _manifest_dirs(manifest_dir):
        candidates: list[tuple[pd.Timestamp, dict[str, Any], Path]] = []
        session_dir = directory / "openf1_sessions"
        for path in session_dir.glob(f"session_{session_key}_*.json"):
            try:
                manifest = _load_json(path)
            except DashboardDataError:
                continue
            if manifest.get("status") not in READABLE_STATUSES:
                continue
            endpoints = manifest.get("endpoints", {})
            if not all(
                    isinstance(endpoints.get(name), dict)
                    and endpoints[name].get("status") in READABLE_STATUSES
                    for name in required
            ):
                continue
            candidates.append((_manifest_timestamp(manifest, path), manifest, path))
        if candidates:
            _, manifest, path = max(candidates, key=lambda item: (item[0], item[2].name))
            return manifest, path
    requested = ", ".join(required) or "session metadata"
    raise DashboardDataError(
        f"No readable manifest for session {session_key} contains: {requested}."
    )


def load_session_bundle(
        session_key: int,
        endpoints: Iterable[str],
        *,
        layer: str = "silver",
        optional_endpoints: Iterable[str] = (),
        manifest_dir: Path | None = None,
) -> SessionBundle:
    required = tuple(dict.fromkeys(endpoints))
    optional = tuple(name for name in dict.fromkeys(optional_endpoints) if name not in required)
    manifest, manifest_path = select_session_manifest(
        session_key,
        required,
        manifest_dir=manifest_dir,
    )
    path_key = "silver_path" if layer == "silver" else "raw_path"
    hash_key = "silver_sha256" if layer == "silver" else "raw_sha256"
    frames: dict[str, pd.DataFrame] = {}
    missing: list[str] = []
    endpoint_results = manifest.get("endpoints", {})
    for endpoint in (*required, *optional):
        result = endpoint_results.get(endpoint)
        if not isinstance(result, dict) or result.get("status") not in READABLE_STATUSES:
            if endpoint in required:
                raise DashboardDataError(
                    f"Session {session_key} has no readable {endpoint} data."
                )
            missing.append(endpoint)
            continue
        path_value = result.get(path_key)
        if not path_value:
            if endpoint in required:
                raise DashboardDataError(
                    f"Session {session_key} has no {layer} path for {endpoint}."
                )
            missing.append(endpoint)
            continue
        try:
            frames[endpoint] = _read_verified_parquet(
                str(path_value),
                str(result[hash_key]) if result.get(hash_key) else None,
            )
        except DashboardDataError:
            if endpoint in required:
                raise
            missing.append(endpoint)
    status = "partial" if missing or manifest.get("status") == "partial" else str(manifest["status"])
    return SessionBundle(
        session_key=session_key,
        status=status,
        frames=frames,
        manifest=manifest,
        manifest_path=manifest_path,
        missing=tuple(missing),
    )


def load_latest_standings(
        catalog: SeasonCatalog,
        endpoint: str,
        *,
        manifest_dir: Path | None = None,
) -> pd.DataFrame:
    if endpoint not in {"championship_drivers", "championship_teams"}:
        raise DashboardDataError(f"Unsupported standing endpoint: {endpoint}")
    completed = catalog.sessions[catalog.sessions["status"].eq("completed")].copy()
    completed["scheduled_end_utc"] = pd.to_datetime(
        completed["scheduled_end_utc"], utc=True, errors="coerce"
    )
    completed = completed.sort_values("scheduled_end_utc", ascending=False)
    for session_id in completed["session_id"]:
        session_key = source_session_key(session_id)
        try:
            return load_session_bundle(
                session_key,
                (endpoint,),
                manifest_dir=manifest_dir,
            ).frames[endpoint]
        except DashboardDataError:
            continue
    return pd.DataFrame()


def load_scoring_standings(
    catalog: SeasonCatalog,
    calendar: pd.DataFrame,
    endpoint: str,
    as_of: pd.Timestamp,
) -> pd.DataFrame:
    entry_columns = {
        "championship_drivers": "driver_number",
        "championship_teams": "team_name",
    }
    entry = entry_columns[endpoint]
    required = {entry, "session_id", "available_at", "position_current", "points_current"}
    completed = calendar.loc[calendar["scheduled_end_utc"].le(as_of)]
    for session in completed.iloc[::-1].itertuples():
        try:
            frame = load_session_bundle(
                source_session_key(session.session_id),
                (endpoint,),
                manifest_dir=catalog.manifest_path.parent,
            ).frames[endpoint]
        except (DashboardDataError, OSError):
            continue
        if (
            frame.empty
            or not required.issubset(frame)
            or frame[entry].isna().any()
            or frame[entry].duplicated().any()
            or not frame["session_id"].eq(session.session_id).fillna(False).all()
        ):
            continue
        available_at = pd.to_datetime(frame["available_at"], utc=True, errors="coerce")
        positions = pd.to_numeric(frame["position_current"], errors="coerce")
        points = pd.to_numeric(frame["points_current"], errors="coerce")
        if (
            available_at.between(session.scheduled_end_utc, as_of).fillna(False).all()
            and positions.isin(range(1, len(frame) + 1)).all()
            and points.notna().all()
            and all(math.isfinite(value) for value in points)
        ):
            return frame.assign(position_current=positions.astype(int), points_current=points)
    return pd.DataFrame()


def load_standings_history(
        catalog: SeasonCatalog,
        endpoint: str,
        *,
        manifest_dir: Path | None = None,
) -> pd.DataFrame:
    if endpoint not in {"championship_drivers", "championship_teams"}:
        raise DashboardDataError(f"Unsupported standing endpoint: {endpoint}")
    race_sessions = catalog.sessions[
        catalog.sessions["status"].eq("completed")
        & catalog.sessions["session_type"].astype(str).str.casefold().eq("race")
    ].sort_values("scheduled_end_utc")
    frames: list[pd.DataFrame] = []
    for session_id in race_sessions["session_id"]:
        session_key = source_session_key(session_id)
        try:
            frame = load_session_bundle(
                session_key,
                (endpoint,),
                manifest_dir=manifest_dir,
            ).frames[endpoint]
        except DashboardDataError:
            continue
        frames.append(frame)
    if not frames:
        return pd.DataFrame()
    entity_column = "driver_number" if endpoint == "championship_drivers" else "team_name"
    return pd.concat(frames, ignore_index=True).drop_duplicates(
        ["session_id", entity_column], keep="last"
    )


def load_season_results(
        catalog: SeasonCatalog,
        *,
        manifest_dir: Path | None = None,
) -> pd.DataFrame:
    race_sessions = catalog.sessions[
        catalog.sessions["status"].eq("completed")
        & catalog.sessions["session_type"].astype(str).str.casefold().eq("race")
        ]
    frames: list[pd.DataFrame] = []
    for session_id in race_sessions["session_id"]:
        session_key = source_session_key(session_id)
        try:
            frame = load_session_bundle(
                session_key,
                ("session_result",),
                manifest_dir=manifest_dir,
            ).frames["session_result"]
        except DashboardDataError:
            continue
        frames.append(frame)
    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True).drop_duplicates(
        ["session_id", "driver_number"], keep="last"
    )


def load_f1_5_season(
    catalog: SeasonCatalog,
    *,
    manifest_dir: Path | None = None,
) -> F15SeasonData:
    kinds = catalog.sessions["session_name"].str.strip().str.casefold()
    sessions = catalog.sessions.loc[
        catalog.sessions["status"].eq("completed") & kinds.isin(("race", "sprint"))
    ].sort_values("scheduled_start_utc").copy()
    sessions["session_kind"] = kinds.loc[sessions.index]
    sessions["data_status"] = "unavailable"
    result_columns = ["session_id", "driver_number", "position", "dnf", "dns", "dsq"]
    roster_columns = ["driver_number", "full_name", "team_name"]
    endpoints = ("session_result", "drivers")
    frames = []
    for session in sessions.itertuples():
        try:
            bundle = load_session_bundle(
                source_session_key(session.session_id), endpoints, manifest_dir=manifest_dir
            )
        except (DashboardDataError, OSError):
            continue
        results, roster = (bundle.frames[endpoint] for endpoint in endpoints)
        if (
            results.empty
            or not set(result_columns).issubset(results)
            or not set(roster_columns).issubset(roster)
            or not results["session_id"].eq(session.session_id).fillna(False).all()
            or results["driver_number"].isna().any()
            or results["driver_number"].duplicated().any()
        ):
            continue
        roster = roster.loc[
            roster["driver_number"].isin(results["driver_number"]), roster_columns
        ].drop_duplicates()
        if roster["driver_number"].duplicated().any():
            continue
        results = results[result_columns].merge(roster, on="driver_number", how="left")
        if not results["team_name"].astype("string").str.strip().fillna("").ne("").all():
            continue

        results["session_kind"] = session.session_kind
        frames.append(results)
        endpoint_statuses = {bundle.manifest["endpoints"][key]["status"] for key in endpoints}
        sessions.at[session.Index, "data_status"] = (
            "stale" if "stale" in endpoint_statuses or bundle.status == "stale" else "available"
        )
    if frames:
        results = pd.concat(frames, ignore_index=True)
    else:
        results = pd.DataFrame(columns=[
            *result_columns, "full_name", "team_name", "session_kind"
        ])
    return F15SeasonData(sessions, results)


def load_starting_grids(
        catalog: SeasonCatalog,
        *,
        manifest_dir: Path | None = None,
) -> pd.DataFrame:
    completed = catalog.sessions[catalog.sessions["status"].eq("completed")]
    qualifying = completed[
        completed["session_name"].astype(str).str.casefold().eq("qualifying")
    ]
    races = completed[
        completed["session_name"].astype(str).str.casefold().eq("race")
    ]
    frames: list[pd.DataFrame] = []
    for race in races.itertuples():
        matching = qualifying[qualifying["meeting_id"].eq(race.meeting_id)]
        if len(matching) != 1:
            continue
        try:
            frame = load_session_bundle(
                source_session_key(matching.iloc[0]["session_id"]),
                ("starting_grid",),
                manifest_dir=manifest_dir,
            ).frames["starting_grid"].copy()
        except DashboardDataError:
            continue
        if frame.empty:
            continue
        frame["grid_session_id"] = frame["session_id"]
        frame["session_id"] = race.session_id
        frames.append(frame)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def load_qualifying_results(
        catalog: SeasonCatalog,
        *,
        manifest_dir: Path | None = None,
) -> pd.DataFrame:
    # Sprint Qualifying belongs to the Sprint, which load_season_results counts as a race.
    qualifying_sessions = catalog.sessions[
        catalog.sessions["status"].eq("completed")
        & catalog.sessions["session_name"].astype(str).str.casefold().isin(
            ("qualifying", "sprint qualifying")
        )
    ]
    frames: list[pd.DataFrame] = []
    for session_id in qualifying_sessions["session_id"]:
        session_key = source_session_key(session_id)
        try:
            frame = load_session_bundle(
                session_key,
                ("session_result",),
                manifest_dir=manifest_dir,
            ).frames["session_result"]
        except DashboardDataError:
            continue
        frames.append(frame)
    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True).drop_duplicates(
        ["session_id", "driver_number"], keep="last"
    )


def _forecast_location_matches(manifest: dict, reviewed: dict) -> bool:
    context = manifest.get("context") or {}
    selection = manifest.get("selection", {})
    reference = manifest.get("jobs", {}).get("wikidata", {}).get("reference", {})
    key = context.get("source_circuit_key", reference.get("source_circuit_key"))
    mapping = reviewed.get(key)
    if mapping is None:
        return True
    host = meeting_host(selection.get("meeting_key"), key)
    country = host[0] if host else context.get("circuit_country")
    return (
        reference.get("wikidata_entity_id") == mapping.entity_id
        and (not country or reviewed_host_matches(mapping, country))
    )


def load_forecast(
        session_key: int,
        *,
        manifest_dir: Path | None = None,
) -> pd.DataFrame:
    reviewed, _ = load_reviewed_circuits()
    for directory in _manifest_dirs(manifest_dir):
        candidates: list[tuple[pd.Timestamp, Path, str | None]] = []
        for path in directory.glob("weekend_weather_pipeline_*.json"):
            try:
                manifest = _load_json(path)
            except DashboardDataError:
                continue
            selection = manifest.get("selection", {})
            job = manifest.get("jobs", {}).get("open_meteo", {})
            if (
                    selection.get("target_session_key") != session_key
                    or not isinstance(job, dict)
                    or job.get("status") not in READABLE_STATUSES
                    or not job.get("curated_path")
                    or not _forecast_location_matches(manifest, reviewed)
            ):
                continue
            completed_at = pd.to_datetime(
                str(manifest.get("completed_at", "")), utc=True, errors="coerce"
            )
            if not isinstance(completed_at, pd.Timestamp) or pd.isna(completed_at):
                completed_at = pd.Timestamp(path.stat().st_mtime, unit="s", tz="UTC")
            candidates.append(
                (completed_at, _project_path(str(job["curated_path"])), job.get("curated_sha256"))
            )
        if candidates:
            _, data_path, expected_hash = max(candidates, key=lambda item: item[0])
            return _read_verified_parquet(
                str(data_path), str(expected_hash) if expected_hash else None
            )
    return pd.DataFrame()


def load_weekend_weather_metadata(
    session_keys: Iterable[int], *, manifest_dir: Path | None = None,
) -> tuple[dict[str, tuple[float, float]], dict[int, float]]:
    requested = set(session_keys)
    coordinates: dict[str, tuple[float, float]] = {}
    elevations: dict[int, float] = {}
    reviewed, _ = load_reviewed_circuits()
    for directory in _manifest_dirs(manifest_dir):
        manifests = []
        for path in directory.glob("weekend_weather_pipeline_*.json"):
            try:
                manifests.append(_load_json(path))
            except DashboardDataError:
                continue
        manifests.sort(key=lambda manifest: str(manifest.get("completed_at", "")), reverse=True)
        for manifest in manifests:
            if not _forecast_location_matches(manifest, reviewed):
                continue
            jobs = manifest.get("jobs", {})
            wikidata = jobs.get("wikidata", {})
            reference = wikidata.get("reference", {})
            lat, lon = reference.get("latitude"), reference.get("longitude")
            if (
                wikidata.get("status") in READABLE_STATUSES
                and reference.get("crs") == "EPSG:4326"
                and isinstance(reference.get("source_circuit_key"), int)
                and isinstance(lat, (int, float)) and -90 <= lat <= 90
                and isinstance(lon, (int, float)) and -180 <= lon <= 180
            ):
                coordinates.setdefault(f"openf1:circuit:{reference['source_circuit_key']}", (lat, lon))
            key = manifest.get("selection", {}).get("target_session_key")
            forecast = jobs.get("open_meteo", {})
            if key not in requested or key in elevations or forecast.get("status") not in READABLE_STATUSES:
                continue
            try:
                frame = _read_verified_parquet(forecast["curated_path"], forecast.get("curated_sha256"))
            except (DashboardDataError, KeyError):
                continue
            measured = pd.to_numeric(frame.get("elevation", pd.Series(dtype=float)), errors="coerce").dropna()
            if not measured.empty and math.isfinite(measured.iloc[0]):
                elevations[key] = float(measured.iloc[0])
    return coordinates, elevations


def load_qualifying_prediction(
        session_key: int,
        *,
        manifest_dir: Path | None = None,
) -> QualifyingPrediction | None:
    for directory in _manifest_dirs(manifest_dir):
        candidates: list[tuple[pd.Timestamp, dict[str, Any], Path]] = []
        calculation_dir = directory / "calculations"
        for path in calculation_dir.glob(
            f"qualifying_prediction_{session_key}_*.json"
        ):
            try:
                snapshot = _load_json(path)
            except DashboardDataError:
                continue
            if (
                    snapshot.get("calculation_type") != "qualifying_prediction"
                    or snapshot.get("status") not in READABLE_STATUSES
                    or not snapshot.get("output_reference")
            ):
                continue
            calculated_at = pd.to_datetime(
                str(snapshot.get("calculated_at", "")), utc=True, errors="coerce"
            )
            if not isinstance(calculated_at, pd.Timestamp) or pd.isna(calculated_at):
                calculated_at = pd.Timestamp(path.stat().st_mtime, unit="s", tz="UTC")
            candidates.append((calculated_at, snapshot, path))
        if candidates:
            _, snapshot, path = max(
                candidates, key=lambda item: (item[0], item[2].name)
            )
            rows = _read_verified_parquet(
                str(snapshot["output_reference"]),
                str(snapshot["output_sha256"]) if snapshot.get("output_sha256") else None,
            )
            expected_rows = snapshot.get("row_count")
            if expected_rows is not None and len(rows) != int(expected_rows):
                raise DashboardDataError(
                    f"Qualifying prediction has {len(rows)} rows; expected {expected_rows}."
                )
            return QualifyingPrediction(rows, snapshot, path)
    return None


def load_race_strategy(
    session_key: int,
    focus_driver: int,
    *,
    manifest_dir: Path | None = None,
) -> RaceStrategy | None:
    for directory in _manifest_dirs(manifest_dir):
        candidates: list[tuple[pd.Timestamp, dict[str, Any], Path]] = []
        calculation_dir = directory / "calculations"
        for path in calculation_dir.glob(
            f"race_strategy_{session_key}_{focus_driver}_*.json"
        ):
            try:
                snapshot = _load_json(path)
            except DashboardDataError:
                continue
            if (
                snapshot.get("calculation_type") != "race_strategy"
                or snapshot.get("status") not in READABLE_STATUSES
                or not isinstance(snapshot.get("outputs"), dict)
            ):
                continue
            calculated_at = pd.to_datetime(
                str(snapshot.get("calculated_at", "")), utc=True, errors="coerce"
            )
            if not isinstance(calculated_at, pd.Timestamp) or pd.isna(calculated_at):
                calculated_at = pd.Timestamp(path.stat().st_mtime, unit="s", tz="UTC")
            candidates.append((calculated_at, snapshot, path))
        if not candidates:
            continue
        _, snapshot, path = max(candidates, key=lambda item: (item[0], item[2].name))
        outputs = snapshot["outputs"]
        recommendation_output = outputs.get("recommendations", {})
        evaluation_output = outputs.get("evaluations", {})
        recommendations = _read_verified_parquet(
            str(recommendation_output["reference"]),
            str(recommendation_output.get("sha256"))
            if recommendation_output.get("sha256")
            else None,
        )
        evaluations = _read_verified_parquet(
            str(evaluation_output["reference"]),
            str(evaluation_output.get("sha256"))
            if evaluation_output.get("sha256")
            else None,
        )
        if len(recommendations) != int(recommendation_output.get("row_count", len(recommendations))):
            raise DashboardDataError("Race strategy recommendation row count is invalid.")
        if len(evaluations) != int(evaluation_output.get("row_count", len(evaluations))):
            raise DashboardDataError("Race strategy evaluation row count is invalid.")
        return RaceStrategy(recommendations, evaluations, snapshot, path)
    return None
