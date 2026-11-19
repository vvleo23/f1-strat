from __future__ import annotations

import pandas as pd

SCORING_SEASONS = frozenset({2025, 2026})
ANNOUNCED_SESSIONS = {"race": 24, "sprint": 6}
POINTS_PER_SESSION = {"drivers": (25, 8), "constructors": (43, 15)}


def scoring_calendar(sessions: pd.DataFrame) -> pd.DataFrame | None:
    kinds = sessions["session_name"].str.strip().str.casefold()
    calendar = sessions.loc[
        kinds.isin(ANNOUNCED_SESSIONS) & sessions["superseded_by_session_id"].isna()
    ].copy()
    calendar["session_kind"] = kinds.loc[calendar.index]
    if (
        calendar["session_kind"].value_counts().to_dict() != ANNOUNCED_SESSIONS
        or calendar.duplicated(["meeting_id", "session_kind"]).any()
        or calendar["status"].eq("postponed").any()
    ):
        return None

    calendar = calendar.loc[
        ~calendar["is_cancelled"] & calendar["status"].ne("cancelled")
    ].copy()
    calendar["scheduled_end_utc"] = pd.to_datetime(
        calendar["scheduled_end_utc"], utc=True, errors="coerce"
    )
    if calendar.empty or calendar["scheduled_end_utc"].isna().any():
        return None
    return calendar.sort_values("scheduled_end_utc")


def remaining_points(championship: str, grand_prix: int, sprints: int) -> int:
    race_points, sprint_points = POINTS_PER_SESSION[championship]
    return race_points * grand_prix + sprint_points * sprints


def position_ranges(standings: pd.DataFrame, points_available: int) -> pd.DataFrame:
    ranges = standings.sort_values("position_current").copy()
    if points_available == 0:
        ranges["best_position"] = ranges["position_current"]
        ranges["worst_position"] = ranges["position_current"]
        return ranges

    points = ranges["points_current"]
    ranges["best_position"] = [
        1 + int(points.gt(total + points_available).sum()) for total in points
    ]
    ranges["worst_position"] = [
        int(points.ge(total - points_available).sum()) for total in points
    ]
    return ranges
