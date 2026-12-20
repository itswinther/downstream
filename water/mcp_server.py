"""The episode's tools over MCP (streamable HTTP), for the Harbor task.

One server process holds one hidden episode: DOWNSTREAM_SEED picks the scenario and
WATER_SALT (if set) salts it. The agent's container never sees either. After every call
the server writes the seed and the list of calls to STATE_PATH; the verifier replays
those calls through a fresh episode (env.replay) to compute the reward, so the reward
never depends on anything the agent could write.

    DOWNSTREAM_SEED=dev:1 python -m water.mcp_server
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from . import env as E
from . import world as W  # noqa: F401  (constants for readers)

SEED = os.environ.get("DOWNSTREAM_SEED", "dev:1")
STATE_PATH = Path(os.environ.get("STATE_PATH", "/var/lib/downstream/state.json"))

episode = E.Episode(SEED)
tools = episode.tools()
calls: list[dict] = []


def _save() -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=STATE_PATH.parent)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"seed": SEED, "salted": bool(E.SALT), "salt_id": E.salt_id(), "calls": calls}, f)
    os.replace(tmp, STATE_PATH)


def _call(name: str, **args) -> dict:
    out = E.call(tools, name, args)
    calls.append({"tool": name, "args": args})
    _save()
    return out


mcp = FastMCP("downstream", host="0.0.0.0", port=int(os.environ.get("PORT", "8000")),
              instructions="The response desk's tools for a contamination incident on EPANET Net3.")


@mcp.tool()
def get_status() -> dict:
    """Hour, crews free, valves, flushes, notices, samples and results, valve checks, cut-off junctions. Free."""
    return _call("get_status")


@mcp.tool()
def get_network() -> dict:
    """Junctions (population, demand, zone), pipes, pumps, tanks, pump controls, sensors, unverified valves. Free."""
    return _call("get_network")


@mcp.tool()
def get_sensor_readings() -> dict:
    """Hours at which each sensor reported a detection, up to now. Free."""
    return _call("get_sensor_readings")


@mcp.tool()
def get_records() -> dict:
    """Past field surveys of this network: metered demand vs the model per zone, unverified valves found closed. Free."""
    return _call("get_records")


@mcp.tool()
def grab_sample(node: str) -> dict:
    """Take a grab sample at a junction now; the lab result comes back after 2 h. Takes one crew for this hour."""
    return _call("grab_sample", node=node)


@mcp.tool()
def check_valve(pipe: str) -> dict:
    """A crew checks whether a pipe's valve is closed in the field; report after an hour. Takes one crew for this hour."""
    return _call("check_valve", pipe=pipe)


@mcp.tool()
def close_pipe(pipe: str) -> dict:
    """Close a pipe from this hour on. Takes one crew for this hour."""
    return _call("close_pipe", pipe=pipe)


@mcp.tool()
def open_pipe(pipe: str) -> dict:
    """Reopen a closed pipe from this hour on. Takes one crew for this hour."""
    return _call("open_pipe", pipe=pipe)


@mcp.tool()
def flush(node: str, hours: int) -> dict:
    """Open a hydrant at a junction (500 gpm) for 1 to 6 hours. Takes one crew for this hour."""
    return _call("flush", node=node, hours=hours)


@mcp.tool()
def issue_notice(nodes: list[str]) -> dict:
    """Do-not-drink notice at these junctions from this hour to the end. Irreversible."""
    return _call("issue_notice", nodes=list(nodes))


@mcp.tool()
def run_model(source_node: str, source_start: int, use_current_plan: bool, closed: list[dict],
              flushes: list[dict], field_demand: list[dict], field_closed: list[str],
              junctions: list[str]) -> dict:
    """The modelling team runs the recorded hydraulic model for one source hypothesis and plan,
    optionally in a hypothesised field state. Costs 15 minutes of response time.
    source_node: junction, or "" for clean water. source_start: hour 2 to 8.
    use_current_plan: true for your valves and hydrants so far; false for the plan in closed/flushes.
    closed: [{pipe, from_hour, to_hour (-1 = stays closed)}]. flushes: [{node, start_hour, hours}].
    field_demand: [{zone: NE|NW|SE|SW, multiplier}]. field_closed: unverified valves hypothesised closed.
    junctions: up to 12 junctions to return hourly (sensors are always returned)."""
    return _call("run_model", source_node=source_node, source_start=source_start, use_current_plan=use_current_plan,
                 closed=list(closed), flushes=list(flushes), field_demand=list(field_demand),
                 field_closed=list(field_closed), junctions=list(junctions))


@mcp.tool()
def advance(hours: int) -> dict:
    """Let time pass: 1 to 6 hours."""
    return _call("advance", hours=hours)


@mcp.tool()
def end_response() -> dict:
    """Stop. The rest of the response runs without you."""
    return _call("end_response")


if __name__ == "__main__":
    _save()                 # a run with no calls (do nothing) still leaves a state to grade
    mcp.run(transport="streamable-http")
