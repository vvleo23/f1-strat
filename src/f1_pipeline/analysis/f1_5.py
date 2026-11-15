from __future__ import annotations

import pandas as pd

POINTS_BY_SESSION = {
    "race": (25, 18, 15, 12, 10, 8, 6, 4, 2, 1),
    "sprint": (8, 7, 6, 5, 4, 3, 2, 1),
}


def score_results(
    results: pd.DataFrame,
    excluded_teams: set[str],
    excluded_drivers: set[int],
) -> pd.DataFrame:
    scored = results.loc[
        ~results["team_name"].isin(excluded_teams)
        & ~results["driver_number"].isin(excluded_drivers)
    ].sort_values("position", kind="stable").copy()
    classified = scored["position"].notna() & ~(
        scored["dns"].fillna(False) | scored["dsq"].fillna(False)
    )
    scored["f1_5_position"] = (
        scored.loc[classified].groupby("session_id").cumcount().add(1).astype("Int64")
    )
    scored["f1_5_points"] = 0
    for kind, points in POINTS_BY_SESSION.items():
        mask = classified & scored["session_kind"].eq(kind)
        scored.loc[mask, "f1_5_points"] = (
            scored.loc[mask, "f1_5_position"]
            .map(dict(enumerate(points, start=1)))
            .fillna(0)
            .astype(int)
        )
    scored["result_status"] = "Unclassified"
    scored.loc[classified, "result_status"] = "Classified"
    for flag, label in (("dnf", "DNF"), ("dns", "DNS"), ("dsq", "DSQ")):
        scored.loc[scored[flag].fillna(False), "result_status"] = label
    return scored


def championship_standings(scored: pd.DataFrame, entity: str) -> pd.DataFrame:
    standings = scored.groupby(entity, as_index=False)["f1_5_points"].sum()
    race_finishes = scored.loc[
        scored["session_kind"].eq("race") & scored["f1_5_position"].notna()
    ]
    finish_counts = race_finishes.groupby(entity)["f1_5_position"].value_counts()
    last_place = int(race_finishes["f1_5_position"].max()) if not race_finishes.empty else 0
    standings["countback"] = [
        tuple(finish_counts.get((entry, place), 0) for place in range(1, last_place + 1))
        for entry in standings[entity]
    ]
    standings = standings.sort_values(
        ["f1_5_points", "countback", entity], ascending=[False, False, True]
    ).reset_index(drop=True)
    tied = standings["f1_5_points"].eq(standings["f1_5_points"].shift()) & standings[
        "countback"
    ].eq(standings["countback"].shift())
    standings["rank"] = pd.Series(standings.index + 1, dtype="Int64").mask(tied).ffill()
    return standings[["rank", entity, "f1_5_points"]]
