from __future__ import annotations

import re
from collections import defaultdict
from html import escape

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from f1_pipeline.analysis.championship_positions import (
    SCORING_SEASONS,
    position_ranges,
    remaining_points,
    scoring_calendar,
)
from f1_pipeline.dashboard.read_models import (
    DashboardDataError,
    SeasonCatalog,
    load_scoring_standings,
    load_session_bundle,
    source_session_key,
)

CHART_BACKGROUND = "#111926"
CHART_TEXT = "#e8eef8"
NEUTRAL_TEAM_COLOR = "#8b9db6"


@st.cache_data(show_spinner=False, ttl=60)
def _standings(catalog: SeasonCatalog, calendar: pd.DataFrame, endpoint: str) -> pd.DataFrame:
    return load_scoring_standings(catalog, calendar, endpoint, pd.Timestamp.now(tz="UTC"))


@st.cache_data(show_spinner=False, ttl=60)
def _snapshot_roster(catalog: SeasonCatalog, session_id: str) -> pd.DataFrame:
    try:
        return load_session_bundle(
            source_session_key(session_id), ("drivers",), manifest_dir=catalog.manifest_path.parent
        ).frames["drivers"]
    except (DashboardDataError, OSError):
        return pd.DataFrame()


def _rank_text_color(color: str) -> str:
    red, green, blue = (int(color[start:start + 2], 16) for start in (1, 3, 5))
    brightness = 0.2126 * red + 0.7152 * green + 0.0722 * blue
    return CHART_BACKGROUND if brightness >= 145 else "#ffffff"


def _position_chart(
    rows: pd.DataFrame, names: list[str], colors: list[str], final: bool
) -> go.Figure:
    figure = go.Figure()
    rails = defaultdict(list)
    for row_index, (row, color) in enumerate(zip(rows.itertuples(), colors)):
        if row_index % 2 == 0:
            figure.add_hrect(
                y0=row_index - 0.5, y1=row_index + 0.5,
                fillcolor="#192435", line_width=0, layer="below",
            )
        if row.best_position < row.worst_position:
            rails[color].append((row_index, row))

    for color, intervals in rails.items():
        line_x, line_y = [], []
        cap_x, cap_y, cap_text = [], [], []
        for row_index, row in intervals:
            line_x.extend((row.best_position, row.worst_position, None))
            line_y.extend((row_index, row_index, None))
            for boundary in (row.best_position, row.worst_position):
                cap_x.append(boundary)
                cap_y.append(row_index)
                cap_text.append("" if boundary == row.position_current else str(boundary))
        figure.add_scatter(
            x=line_x, y=line_y, mode="lines", line={"color": color, "width": 16},
            showlegend=False, hoverinfo="skip",
        )
        figure.add_scatter(
            x=cap_x, y=cap_y, mode="markers+text", text=cap_text, textposition="middle center",
            marker={"size": 16, "color": color},
            textfont={"size": 10, "color": _rank_text_color(color)},
            showlegend=False, hoverinfo="skip",
        )

    fixed_rows = rows["best_position"].eq(rows["worst_position"]).tolist()
    for fixed, legend in ((False, "Snapshot position"), (True, "Fixed rank")):
        indices = [index for index, is_fixed in enumerate(fixed_rows) if is_fixed == fixed]
        if not indices:
            continue
        selected = rows.iloc[indices]
        ranks = selected["position_current"].tolist()
        marker_colors = [colors[index] if fixed else "#f0f5ff" for index in indices]
        hover_details = (
            "Final position: %{x}" if final else
            "Snapshot position: %{x}<br>End position range: %{customdata[1]}–%{customdata[2]}"
        )
        figure.add_scatter(
            x=ranks, y=indices, mode="markers+text", text=[str(rank) for rank in ranks],
            textposition="middle center", name="Final position" if final else legend,
            marker={
                "size": 20, "color": marker_colors,
                "line": {"color": CHART_TEXT if fixed else CHART_BACKGROUND, "width": 1.5},
            },
            textfont={"size": 10, "color": [_rank_text_color(color) for color in marker_colors]},
            customdata=list(zip(
                [escape(names[index]) for index in indices], selected["best_position"],
                selected["worst_position"], selected["points_current"],
            )),
            hovertemplate=(
                f"<b>%{{customdata[0]}}</b><br>{hover_details}"
                "<br>Points: %{customdata[3]}<extra></extra>"
            ),
        )

    figure.update_layout(
        height=max(225, 28 * len(rows) + 106),
        margin={"l": 16, "r": 22, "t": 52, "b": 38},
        paper_bgcolor=CHART_BACKGROUND,
        plot_bgcolor=CHART_BACKGROUND,
        font={"family": "Inter, system-ui, sans-serif", "color": CHART_TEXT, "size": 12},
        hovermode="y",
        legend={"orientation": "h", "y": -0.035, "itemclick": False, "itemdoubleclick": False},
        xaxis={
            "side": "top",
            "dtick": 1,
            "range": [0.45, len(rows) + 0.55],
            "gridcolor": "#354258",
            "zeroline": False,
            "fixedrange": True,
        },
        yaxis={
            "tickvals": list(range(len(rows))),
            "ticktext": [
                f"<span style='color:{color}'>●</span>  {escape(name)}"
                for name, color in zip(names, colors)
            ],
            "range": [len(rows) - 0.5, -0.5],
            "automargin": True,
            "showgrid": False,
            "fixedrange": True,
        },
    )
    return figure


def render_final_position_ranges(catalog: SeasonCatalog, drivers: pd.DataFrame) -> None:
    st.subheader("Final position ranges")
    if catalog.season not in SCORING_SEASONS:
        st.info("Verified scoring rules for this calculation are unavailable for this season.")
        return
    calendar = scoring_calendar(catalog.sessions)
    if calendar is None:
        st.info("A complete local Grand Prix and Sprint calendar is required.")
        return

    championship = st.segmented_control(
        "Championship", ["Drivers", "Constructors"], default="Drivers", required=True,
        key=f"final_position_championship_{catalog.season}",
    )
    endpoint = "championship_drivers" if championship == "Drivers" else "championship_teams"
    standings = _standings(catalog, calendar, endpoint)
    if standings.empty:
        st.info("No usable local championship standings are available after a Grand Prix or Sprint.")
        return

    snapshot = calendar.loc[calendar["session_id"].eq(standings["session_id"].iloc[0])].iloc[0]
    later = calendar.loc[calendar["scheduled_end_utc"].gt(snapshot["scheduled_end_utc"])]
    ended = later["scheduled_end_utc"].le(pd.Timestamp.now(tz="UTC"))
    races = later["session_kind"].eq("race")
    grand_prix, sprints = int(races.sum()), int((~races).sum())
    meeting_names = catalog.meetings.set_index("meeting_id")["meeting_name"].to_dict()
    meeting = meeting_names[snapshot["meeting_id"]]
    date = snapshot["scheduled_end_utc"].strftime("%d %b %Y")
    st.caption(f"Standings after {meeting} · {snapshot['session_name']} · {date} UTC")
    if ended.any():
        missing_sessions = [
            f"{meeting_names[row.meeting_id]} (Sprint)" if row.session_kind == "sprint"
            else meeting_names[row.meeting_id]
            for row in later.loc[ended].itertuples()
        ]
        st.warning(
            "Results missing from this snapshot for sessions past their scheduled end "
            f"· {', '.join(missing_sessions)}"
        )
    if not later.empty:
        st.caption(
            f"Upcoming sessions · Grand Prix {int((~ended & races).sum())} "
            f"· Sprints {int((~ended & ~races).sum())}"
        )

    points = remaining_points(championship.casefold(), grand_prix, sprints)
    rows = position_ranges(standings, points)
    team_colors = {}
    for team in catalog.teams.itertuples():
        color = str(team.team_colour).lstrip("#")
        if re.fullmatch(r"[0-9a-fA-F]{6}", color):
            team_colors[team.team_name] = f"#{color}"
    if championship == "Drivers":
        roster = _snapshot_roster(catalog, snapshot["session_id"])
        columns = ["driver_number", "full_name", "team_name"]
        identities = pd.concat([roster.reindex(columns=columns), drivers[columns]])
        names_by_number = (
            identities.dropna(subset=["full_name"]).drop_duplicates("driver_number")
            .set_index("driver_number")["full_name"]
        )
        names = [
            str(names_by_number.get(number, f"#{number}")) for number in rows["driver_number"]
        ]
        teams_by_number = (
            roster.reindex(columns=["driver_number", "team_name"])
            .drop_duplicates("driver_number").set_index("driver_number")["team_name"]
        )
        teams = rows["driver_number"].map(teams_by_number)
    else:
        teams = rows["team_name"]
        names = teams.tolist()
    colors = [team_colors.get(team, NEUTRAL_TEAM_COLOR) for team in teams]
    with st.container(key="championship_rank_matrix"):
        st.html(
            f"<style>.st-key-championship_rank_matrix {{ overflow-x: auto; }} "
            f".st-key-championship_rank_matrix [data-testid='stElementContainer']"
            f":has([data-testid='stPlotlyChart']), "
            f".st-key-championship_rank_matrix [data-testid='stPlotlyChart'] "
            f"{{ min-width: {max(500, 175 + 24 * len(rows))}px; }}</style>"
        )
        st.plotly_chart(
            _position_chart(rows, names, colors, final=later.empty),
            width="stretch",
            theme=None,
            config={"displayModeBar": False},
            key=f"final_position_ranges_{catalog.season}_{championship.casefold()}",
        )
    if not later.empty:
        st.caption(
            "Conservative bounds for entries in this snapshot. Shared race results or countback "
            "can rule out positions within a range."
        )
