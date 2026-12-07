from __future__ import annotations

import pandas as pd
import streamlit as st

from f1_pipeline.dashboard.pit_loss import PitLossConfigError, load_pit_loss
from f1_pipeline.dashboard.read_models import (
    DashboardDataError,
    SeasonCatalog,
    load_forecast,
    load_race_strategy,
    load_session_bundle,
    source_meeting_key,
)
from f1_pipeline.dashboard.re_live_component import render_re_live
from f1_pipeline.dashboard.replay_details import (
    cut, forecast_records, pit_records as _pit_records, race_control_records, strategy_evaluations,
    strategy_records, timestamp, weather_records,
)
from f1_pipeline.dashboard.replay_service import build_replay_view, replay_decision_time
from f1_pipeline.dashboard.team_radio import render_radio_archive, replay_radio

REPLAY_CACHE_VERSION = 6


@st.cache_data(show_spinner="Building historical replay…", max_entries=8)
def replay_for(
        session_key: int,
        season: int,
        meeting_key: int,
        circuit_id: str,
        focus_driver: int | None,
        decision_time: str,
        pit_loss_seconds: float | None,
        vsc_pit_loss_seconds: float | None,
        sc_pit_loss_seconds: float | None,
        cache_version: int,
):
    if cache_version != REPLAY_CACHE_VERSION:
        raise ValueError("Unsupported replay cache version.")
    return build_replay_view(
        session_key,
        season=season,
        meeting_key=meeting_key,
        circuit_id=circuit_id,
        focus_driver=focus_driver,
        decision_time=decision_time,
        frame_seconds=4,
        pit_loss_seconds=pit_loss_seconds,
        vsc_pit_loss_seconds=vsc_pit_loss_seconds,
        sc_pit_loss_seconds=sc_pit_loss_seconds,
    )


@st.cache_data(show_spinner=False, max_entries=64)
def session_silver(session_key: int, endpoint: str) -> pd.DataFrame:
    try:
        return load_session_bundle(session_key, (endpoint,)).frames[endpoint]
    except DashboardDataError:
        return pd.DataFrame()


@st.cache_data(show_spinner=False, max_entries=16)
def forecast_for(session_key: int) -> pd.DataFrame:
    return load_forecast(session_key)


def _replay_styles() -> None:
    st.markdown(
        """
        <style>
        [data-testid="stHeader"] { display: none; }
        .stMainBlockContainer { max-width: none; padding: 0.35rem 0.5rem 0; }
        [data-testid="stAppViewBlockContainer"] { max-width: none; }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _return_to_dashboard() -> None:
    st.session_state["view"] = "dashboard"
    for key in ("replay_session_key", "replay_focus_driver", "replay_job_id", "replay_radio_archive"):
        st.session_state.pop(key, None)


def render_session_replay(catalog: SeasonCatalog, session_key: int) -> None:
    _replay_styles()
    session_id = f"openf1:session:{session_key}"
    matches = catalog.sessions[catalog.sessions["session_id"].eq(session_id)]
    if matches.empty:
        st.error("The selected session is not part of this season.")
        return
    selected = matches.iloc[0]
    meeting_rows = catalog.meetings[
        catalog.meetings["meeting_id"].eq(selected["meeting_id"])
    ]
    if meeting_rows.empty:
        st.error("The race weekend for this session is unavailable.")
        return
    meeting = meeting_rows.iloc[0]
    circuit_rows = catalog.circuits[
        catalog.circuits["circuit_id"].eq(meeting["circuit_id"])
    ]
    country_rows = catalog.countries[
        catalog.countries["country_id"].eq(meeting["country_id"])
    ]
    circuit_name = (
        str(circuit_rows.iloc[0].get("circuit_name") or "")
        if not circuit_rows.empty
        else ""
    )
    country_name = (
        str(country_rows.iloc[0].get("country_name") or "")
        if not country_rows.empty
        else ""
    )
    try:
        decision_time = replay_decision_time(
            selected["scheduled_end_utc"],
            session_silver(session_key, "laps"),
        )
    except ValueError:
        st.error("The session end time is unavailable.")
        return
    focus_driver = st.session_state.get("replay_focus_driver")
    roster = session_silver(session_key, "drivers")
    if st.session_state.get("replay_radio_archive") == "open":
        if st.button("Back to replay"):
            st.session_state["replay_radio_archive"] = "returned"
            st.rerun()
        render_radio_archive(session_key, roster, focus_driver)
        return
    try:
        pit_loss = load_pit_loss(
            meeting.get("meeting_name"),
            meeting.get("location"),
            circuit_name,
            country_name,
        )
    except PitLossConfigError as exc:
        st.warning(str(exc))
        pit_loss = None
    try:
        view = replay_for(
            session_key,
            catalog.season,
            source_meeting_key(selected["meeting_id"]),
            str(meeting["circuit_id"]),
            focus_driver,
            decision_time.isoformat(),
            pit_loss.seconds if pit_loss is not None else None,
            pit_loss.vsc_seconds if pit_loss is not None else None,
            pit_loss.sc_seconds if pit_loss is not None else None,
            REPLAY_CACHE_VERSION,
        )
    except (DashboardDataError, ValueError, OSError) as exc:
        st.warning(f"Replay data is incomplete: {exc}")
        st.button("Back to dashboard", on_click=_return_to_dashboard)
        return
    observations = cut(session_silver(session_key, "weather"), decision_time)
    race_control = cut(session_silver(session_key, "race_control"), decision_time)
    pits = cut(session_silver(session_key, "pit"), decision_time)
    forecasts = forecast_for(session_key)
    try:
        strategy = load_race_strategy(session_key, focus_driver) if focus_driver is not None else None
    except DashboardDataError as exc:
        st.warning(f"Strategy data is incomplete: {exc}")
        strategy = None
    teams = roster.reindex(columns=["driver_number", "team_name"]).drop_duplicates("driver_number")
    focus_team = teams.set_index("driver_number")["team_name"].get(focus_driver)
    payload = {
        **view.payload,
        "focus_driver": focus_driver,
        "focus_acronym": view.payload["focus_acronym"] if focus_driver is not None else None,
        "focus_team": str(focus_team) if pd.notna(focus_team) and focus_team else None,
        "start_at_end": st.session_state.pop("replay_radio_archive", None) == "returned",
        "team_radio": replay_radio(session_key, roster, decision_time),
        "meeting": {
            "name": str(meeting.get("meeting_name") or "Race Re-Live"),
            "location": str(meeting.get("location") or country_name),
            "circuit": circuit_name,
        },
        "session": {
            "name": str(selected.get("session_name") or "Race"),
            "start": timestamp(selected.get("scheduled_start_utc")),
            "end": decision_time.isoformat(),
        },
        "weather_observations": weather_records(observations),
        "forecasts": forecast_records(forecasts, decision_time),
        "race_control": race_control_records(race_control),
        "pits": _pit_records(pits),
        "availability": {
            "weather": "available" if not observations.empty else "unavailable",
            "forecast": "available" if not forecasts.empty else "unavailable",
            "race_control": "available" if not race_control.empty else "unavailable",
            "pits": "available" if not pits.empty else "unavailable",
        },
        "pit_loss_source": pit_loss.source_asset if pit_loss is not None else None,
        "pit_loss_assumption": (
            pit_loss.neutralized_basis if pit_loss is not None else None
        ),
        "strategy_recommendations": (
            strategy_records(strategy.recommendations) if strategy is not None else []
        ),
        "strategy_evaluations": (
            strategy_evaluations(strategy.evaluations) if strategy is not None else []
        ),
        "strategy_availability": (
            str(strategy.snapshot.get("status", "unavailable"))
            if strategy is not None
            else "unavailable"
        ),
    }
    def open_radio_archive() -> None:
        st.session_state["replay_radio_archive"] = "open"

    render_re_live(
        payload,
        key=f"re_live_{session_key}_{focus_driver}_v{REPLAY_CACHE_VERSION}",
        on_back=_return_to_dashboard,
        on_radio_archive=open_radio_archive,
    )
