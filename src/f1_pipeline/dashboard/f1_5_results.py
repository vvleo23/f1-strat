from __future__ import annotations

import pandas as pd
import streamlit as st

from f1_pipeline.analysis.f1_5 import championship_standings, score_results
from f1_pipeline.dashboard.read_models import F15SeasonData, SeasonCatalog, load_f1_5_season

COMMUNITY_EXCLUSIONS = {
    2025: ("McLaren", "Ferrari", "Red Bull Racing", "Mercedes"),
    2026: ("McLaren", "Ferrari", "Red Bull Racing", "Mercedes"),
}


@st.cache_data(show_spinner="Loading local F1.5 results...")
def _season_data(catalog: SeasonCatalog) -> F15SeasonData:
    return load_f1_5_season(catalog)


def _driver_names(catalog: SeasonCatalog, results: pd.DataFrame) -> dict[int, str]:
    columns = ["driver_number", "full_name"]
    roster = pd.concat([catalog.drivers[columns], results[columns]], ignore_index=True)
    names = roster.dropna(subset=columns).set_index("driver_number")["full_name"].to_dict()
    return {
        int(number): names.get(number) or f"#{int(number)}"
        for number in roster["driver_number"].dropna().unique()
    }


def _exclusions(
    season: int, teams: list[str], driver_names: dict[int, str]
) -> tuple[set[str], set[int]]:
    defaults = [team for team in COMMUNITY_EXCLUSIONS.get(season, ()) if team in teams]
    if season not in COMMUNITY_EXCLUSIONS:
        st.caption("No community preset available")

    teams_key = f"f1_5_excluded_teams_{season}"
    drivers_key = f"f1_5_excluded_drivers_{season}"

    def reset() -> None:
        st.session_state[teams_key] = defaults
        st.session_state[drivers_key] = []

    st.session_state.setdefault(teams_key, defaults)
    st.session_state.setdefault(drivers_key, [])
    team_column, driver_column, reset_column = st.columns([2, 2, 1], vertical_alignment="bottom")
    excluded_teams = team_column.multiselect(
        "Excluded teams", teams, key=teams_key, persist_state="session"
    )
    excluded_drivers = driver_column.multiselect(
        "Excluded drivers",
        sorted(driver_names, key=lambda number: (driver_names[number].casefold(), number)),
        format_func=driver_names.__getitem__,
        key=drivers_key,
        persist_state="session",
    )
    reset_column.button("Reset exclusions", on_click=reset)
    return set(excluded_teams), set(excluded_drivers)


def render_f1_5_results(catalog: SeasonCatalog) -> None:
    data = _season_data(catalog)
    results = data.results
    teams = sorted(
        set(catalog.teams["team_name"].dropna()) | set(results["team_name"].dropna()),
        key=str.casefold,
    )
    driver_names = _driver_names(catalog, results)
    excluded_teams, excluded_drivers = _exclusions(catalog.season, teams, driver_names)

    sessions = data.sessions
    available = sessions.loc[sessions["data_status"].ne("unavailable")]
    races = sessions["session_kind"].eq("race").sum()
    loaded_races = available["session_kind"].eq("race").sum()
    st.caption(
        f"Local results coverage · Grand Prix {loaded_races}/{races} · "
        f"Sprints {len(available) - loaded_races}/{len(sessions) - races}"
    )
    if available.empty:
        st.info("No completed Grand Prix or Sprint results are available for this season.")
        return
    if available["data_status"].eq("stale").any():
        st.warning("Some included session results are marked stale.")

    scored = score_results(results, excluded_teams, excluded_drivers)
    st.subheader("F1.5 standings")
    if scored.empty:
        st.info("No drivers are eligible under the current exclusions.")
    else:
        driver_column, team_column = st.columns(2)
        drivers = championship_standings(scored, "driver_number")
        drivers["driver_number"] = drivers["driver_number"].map(driver_names)
        columns = {"rank": "Rank", "f1_5_points": "F1.5 points"}
        driver_column.markdown("#### Drivers")
        driver_column.dataframe(
            drivers.rename(columns={**columns, "driver_number": "Driver"}), hide_index=True
        )
        team_column.markdown("#### Constructors")
        team_column.dataframe(
            championship_standings(scored, "team_name").rename(columns={**columns, "team_name": "Team"}),
            hide_index=True,
        )

    st.subheader("Session classification")
    meeting_names = catalog.meetings.set_index("meeting_id")["meeting_name"].to_dict()
    labels = {
        row.session_id: (
            f"{meeting_names.get(row.meeting_id, row.meeting_id)} · "
            f"{row.session_name}"
        )
        for row in sessions.iloc[::-1].itertuples()
    }
    session_id = st.selectbox(
        "Session",
        list(labels),
        index=list(labels).index(available.iloc[-1]["session_id"]),
        format_func=labels.__getitem__,
        key=f"f1_5_session_{catalog.season}",
    )
    session_results = scored.loc[scored["session_id"].eq(session_id)].sort_values(
        "f1_5_position", kind="stable"
    )
    if session_id not in set(available["session_id"]):
        st.info("This session has no usable local results with team assignments.")
    elif session_results.empty:
        st.info("All drivers in this session are excluded.")
    else:
        display = session_results.assign(driver=session_results["driver_number"].map(driver_names))
        st.dataframe(
            display.rename(columns={
                "position": "Official position",
                "f1_5_position": "F1.5 position",
                "driver": "Driver",
                "team_name": "Team",
                "result_status": "Status",
                "f1_5_points": "F1.5 points",
            })[["Official position", "F1.5 position", "Driver", "Team", "Status", "F1.5 points"]],
            hide_index=True,
        )
