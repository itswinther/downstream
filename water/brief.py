"""The v5 agent brief, written from the constants so the two cannot drift."""
from __future__ import annotations

from . import world as W


VARIANTS = ("base", "library", "hint")   # disclosure checks; "base" is the environment as shipped

LIBRARY_NOTE = """
## Prepared before the incident
`/desk/library.npz` in your sandbox is the utility's event library: the records' model run
once, with no actions, for every possible source (each junction, each start hour). Arrays:
`nodes`, `starts` (the hypothesis for each row), `junctions`, and `conc[h, j, t]` in mg/L at
hour t. Reading it takes no response time.
"""

HINT_NOTE = """
## Advice from the utility's response plan
You do not need to know the source to protect people. A do-not-drink notice is worth issuing
at a junction once the harm expected there, over the sources still consistent with the
evidence, outweighs the notice's cost; waiting to be sure lets the contamination arrive.
"""


HARNESSES = ("api", "harbor")   # api: this repo's tool loop (water.agent); harbor: OpenCode over MCP

PYTHON_TOOL = {
    "api": """- `python(code)`: runs Python in your own sandbox for analysis (no internet, no hydraulic
  model; numpy, scipy, pandas, networkx; `/desk/network.json` is `get_network`,
  `/desk/records.json` is `get_records`). Takes no response time. Files in /desk persist for
  this response; each call is a fresh process.""",
    "harbor": """- Your shell: Python 3.12 in `/desk` for analysis (no internet, no hydraulic model; numpy,
  scipy, pandas, networkx; `/desk/network.json` is `get_network`, `/desk/records.json` is
  `get_records`). Using it takes no response time. The other tools above are on the
  `downstream` MCP server.""",
}


def brief(variant: str = "base", harness: str = "api") -> str:
    assert variant in VARIANTS, variant
    assert harness in HARNESSES, harness
    return _brief(harness) + {"base": "", "library": LIBRARY_NOTE, "hint": HINT_NOTE}[variant]


def _brief(harness: str = "api") -> str:
    return f"""\
# Contamination response: {W.NETWORK} drinking-water network

You run the response desk of a water utility (EPA's EPANET example network
{W.NETWORK}: two sources, three tanks, two pumps, {len(W.public_network()['junctions'])} junctions, about
{sum(W.population().values()):,} people). A contaminant was injected at one junction for {W.INJ_HOURS} hours,
starting at an unknown whole hour between {W.INJ_START[0]} and {W.INJ_START[1]}. You are alarmed at the first
hour any sensor reports a detection. Your job is to limit how much of it reaches
people's taps, without cutting off or warning more people than necessary.
The response runs until hour {W.SIM_HOURS}; the clock moves only when you call `advance`.

## How you are scored
loss = mg of contaminant delivered to taps after the alarm x {W.EXPOSURE_COST}
     + person-hours under a do-not-drink notice x {W.NOTICE_COST}
     + person-hours with no water at all (cut off by closed pipes) x {W.OUTAGE_COST}
Your score compares your loss with doing nothing (0) and with a strong reference
desk (1). Only what happens in the real network counts, not what you write.

## Tools
Free (no time passes): `get_status`, `get_network` (junctions with population, demand and
demand zone, pipes, pumps, tanks, pump controls, sensors, unverified valves),
`get_sensor_readings`, `get_records` (past field surveys of this network).
You have {W.CREWS} field crews. Each of these takes one crew for the current hour:
- `grab_sample(node)`: lab result after {W.LAB_DELAY} hours (see it in `get_status`). The lab takes up
  to {W.SAMPLE_BUDGET} samples for this incident.
- `check_valve(pipe)`: the crew finds out whether that valve is closed in the field; report after
  {W.CHECK_DELAY} hour (in `get_status`).
- `close_pipe(pipe)` / `open_pipe(pipe)`: changes how water flows from this hour on. Junctions
  cut off from every reservoir and tank get no water (an outage) while they stay cut off.
- `flush(node, hours)`: opens a hydrant that discharges {W.FLUSH_GPM:.0f} gpm for 1 to {W.ADVANCE_MAX} hours; what it
  discharges reaches no one. At most {W.MAX_FLUSHES} hydrants at a time.
At the desk:
- `issue_notice(nodes)`: do-not-drink at those junctions from this hour to the end. Irreversible.
- `run_model(...)`: the modelling team runs the hydraulic model for one hypothesised source
  (junction and start hour, or clean water) and one plan (your valves and hydrants so far, or
  any other), optionally in a hypothesised field state (see below). It returns, for every
  junction the contaminant reaches above {W.DETECTION_LIMIT} mg/L, the first hour and the peak, the hourly
  concentrations at the sensors and at up to 12 junctions you name, and cut-off hours. Each run
  takes {W.RUN_MINUTES} minutes of response time: every {60 // W.RUN_MINUTES} runs, an hour passes and the
  contamination moves on.
{PYTHON_TOOL[harness]}
- `advance(hours)`: 1 to {W.ADVANCE_MAX} hours. `end_response()`: stop; the rest runs without you.

## The model is not the real network
The model comes from the utility's records, and like any utility's records they are
not perfect:
- Actual water use in each demand zone (NE, NW, SE, SW) differs from the model's demands by
  some factor.
- Valves on a few distribution pipes (the unverified valves) have not been exercised in years,
  and some may be closed in the field although the records show them open. They are seized:
  operating one changes nothing, and the crew reports it.
What past field surveys found, one a year: `get_records`. Sensors, samples, valve checks and
cut-off reports measure the real network; `run_model` runs the records' version unless you
give it a field state to try (`field_demand`, `field_closed`).

## Rules
- Injection: {W.INJ_RATE:,.0f} mg/min at one junction (any of them, equally likely) for {W.INJ_HOURS} hours
  from a whole hour in [{W.INJ_START[0]}, {W.INJ_START[1]}] (equally likely). Scenarios are drawn among
  injections that a sensor truly detects by hour 30.
- Sensors at {", ".join(W.SENSORS)}. Each hour each sensor reports a detection with probability
  {1 - W.SENSOR_MISS:.2f} if the concentration there is above {W.SENSOR_THRESHOLD} mg/L, and {W.SENSOR_FALSE} otherwise
  (independently across sensors and hours).
- Grab sample: the concentration at the sample hour times exp(N(0, {W.SAMPLE_SIGMA}^2)); reported as
  "<{W.DETECTION_LIMIT}" below {W.DETECTION_LIMIT} mg/L.
- Hydraulics and quality follow the EPANET model of {W.NETWORK} (pump schedules, tanks, demand
  patterns) in the real field state, {W.SIM_HOURS} hours, hourly steps. Population per junction
  = the model's base demand / {W.GPM_PER_PERSON} gpm.
- Exposure counts drinking demand x concentration at junctions without a notice, from the alarm
  hour on. A notice at hour h covers hours h..{W.SIM_HOURS - 1}.
"""


if __name__ == "__main__":
    print(brief())
