"""Public module: network, rules, simulator. The agent reaches the simulator only
through the `run_model` tool, which costs response time (v5.3).

v5: respond to a contamination of a real drinking-water network (EPANET Net3).

A contaminant is injected at one junction for INJ_HOURS hours, starting at an
unknown hour. Fixed sensors raise noisy hourly detections; the desk is alarmed at
the first true detection. It can take grab samples (lab delay), close and open
pipes (which reroutes flow), flush hydrants, and issue do-not-drink notices.
Hydraulics and water quality are simulated with EPANET through WNTR. The real
network differs from this model in a hidden field state (FieldState).

loss = exposure (mg the public drinks after the alarm) * EXPOSURE_COST
     + notice person-hours * NOTICE_COST + outage person-hours * OUTAGE_COST
score = (loss_nothing - loss) / (loss_nothing - loss_reference)
"""
from __future__ import annotations

import ctypes
import pickle
import os
import tempfile
from collections import OrderedDict
from dataclasses import dataclass, field
from functools import lru_cache

import networkx as nx
import numpy as np
import wntr
from wntr.epanet import toolkit
from wntr.epanet.util import EN
from wntr.network.base import LinkStatus
from wntr.network.controls import ControlAction, Control, SimTimeCondition

NETWORK = "Net3"
SIM_HOURS = 48
INJ_START = (2, 8)             # injection starts at a uniform whole hour in this range
INJ_HOURS = 2
INJ_RATE = 100_000.0           # mg/min of contaminant while injecting
SENSOR_THRESHOLD = 0.5         # mg/L
SENSOR_MISS = 0.10             # a sensor above threshold reports nothing this often, per hour
SENSOR_FALSE = 0.002           # a sensor below threshold reports a detection this often, per hour
LAB_DELAY = 2                  # hours until a grab sample's result is back
SAMPLE_BUDGET = 24             # the lab's capacity for one incident
CREWS = 2                      # field crews: each sample, valve check, valve operation or hydrant
                               # opening takes one crew for the hour
CHECK_DELAY = 1                # hours until a crew reports a valve check
RUN_MINUTES = 15               # response time the modelling team needs for one model run
SAMPLE_SIGMA = 0.2             # lognormal error on a sample result
DETECTION_LIMIT = 0.05         # mg/L; below it the lab reports "<0.05"
FLUSH_GPM = 500.0              # a flushing hydrant discharges this much while open
MAX_FLUSHES = 2                # hydrants open at the same time
ADVANCE_MAX = 6
GPM_PER_PERSON = 0.07          # ~100 gallons per person per day
L_PER_GAL = 3.785
EXPOSURE_COST = 1.0            # per mg drunk
NOTICE_COST = 4.0              # per person-hour under a do-not-drink notice
OUTAGE_COST = 8.0              # per person-hour with no water at all
GPM_PER_M3S = 15850.3

# Sensors: chosen once by scripts/place_sensors.py (greedy, earliest detection over
# all injection nodes and start hours, no actions) and fixed for every scenario.
SENSORS = ["247", "15", "35", "219", "253", "166"]


def _net_path() -> str:
    return os.path.join(os.path.dirname(wntr.__file__), "library", "networks", f"{NETWORK}.inp")


@lru_cache(maxsize=1)
def base_network():
    wn = wntr.network.WaterNetworkModel(_net_path())
    wn.options.time.duration = SIM_HOURS * 3600
    wn.options.time.report_timestep = 3600
    wn.options.quality.parameter = "CHEMICAL"
    return wn


@lru_cache(maxsize=1)
def public_network() -> dict:
    """Everything the desk is told about the network (no hidden state)."""
    wn = base_network()
    juncs = {}
    for j in wn.junction_name_list:
        d = wn.get_node(j).demand_timeseries_list
        base = d[0].base_value * GPM_PER_M3S if d else 0.0
        juncs[j] = {"population": round(base / GPM_PER_PERSON), "base_demand_gpm": round(base, 2),
                    "elevation_ft": round(wn.get_node(j).elevation / 0.3048, 1), "zone": zones()[j]}
    pipes = {}
    for p in wn.pipe_name_list:
        l = wn.get_link(p)
        pipes[p] = {"from": l.start_node_name, "to": l.end_node_name,
                    "length_ft": round(l.length / 0.3048), "diameter_in": round(l.diameter / 0.0254, 1)}
    pumps = {p: {"from": wn.get_link(p).start_node_name, "to": wn.get_link(p).end_node_name}
             for p in wn.pump_name_list}
    return {"network": NETWORK, "junctions": juncs, "pipes": pipes, "pumps": pumps,
            "tanks": list(wn.tank_name_list), "reservoirs": list(wn.reservoir_name_list),
            "controls": [str(wn.get_control(c)) for c in wn.control_name_list],
            "sensors": list(SENSORS), "unverified_valves": unverified_valves()}


def population() -> dict[str, int]:
    return {j: v["population"] for j, v in public_network()["junctions"].items()}


def candidate_nodes() -> list[str]:
    """Every junction can be the injection point."""
    return list(base_network().junction_name_list)


@lru_cache(maxsize=1)
def zones() -> dict[str, str]:
    """Junction -> demand zone (NE, NW, SE, SW: quadrants around the median coordinates)."""
    wn = base_network()
    xy = {j: wn.get_node(j).coordinates for j in wn.junction_name_list}
    mx = float(np.median([x for x, _ in xy.values()]))
    my = float(np.median([y for _, y in xy.values()]))
    return {j: ("N" if y >= my else "S") + ("E" if x >= mx else "W") for j, (x, y) in xy.items()}


@lru_cache(maxsize=1)
def unverified_valves() -> list[str]:
    """Distribution pipes (12-24 in) whose valve has not been exercised in years: any of
    them may be closed in the field although the records show it open. Closing one alone
    cuts no junction off."""
    wn = base_network()
    out = []
    for p in wn.pipe_name_list:
        if 12 <= wn.get_link(p).diameter / 0.0254 <= 24:
            ok = _sources_reachable(wn, {p})
            if all(j in ok for j in wn.junction_name_list):
                out.append(p)
    return out


@lru_cache(maxsize=1)
def records() -> list[dict]:
    """Past field surveys of this network (records.json next to this file)."""
    import json
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "records.json"), encoding="utf-8") as f:
        return json.load(f)


@dataclass(frozen=True)
class FieldState:
    """How the real network differs from the model. The model is FieldState()."""
    demand: tuple = ()      # (zone, multiplier) pairs; zones not listed use 1.0
    closed: tuple = ()      # pipes closed in the field though the records show them open

    def mult(self, junction: str) -> float:
        return dict(self.demand).get(zones()[junction], 1.0)


@dataclass
class Plan:
    """Everything the desk did, as timed changes, on a network in a given field state.
    Hour h means from h:00 on."""
    closed: list = field(default_factory=list)     # (pipe, hour_closed, hour_reopened or None)
    flushes: list = field(default_factory=list)    # (node, hour_start, hours)
    notices: dict = field(default_factory=dict)    # node -> hour issued
    field_state: FieldState = FieldState()

    def key(self):
        return (tuple(sorted(self.closed, key=str)), tuple(sorted(self.flushes)),
                tuple(sorted(self.notices.items())), self.field_state)

    def flow(self) -> "Plan":
        """The parts that change the flow (notices do not)."""
        return Plan(closed=self.closed, flushes=self.flushes, field_state=self.field_state)


def _sources_reachable(wn, closed_now: set) -> set:
    g = nx.Graph()
    g.add_nodes_from(wn.node_name_list)
    for name, link in wn.links():
        if name not in closed_now:
            g.add_edge(link.start_node_name, link.end_node_name)
    ok = set()
    for src in list(wn.reservoir_name_list) + list(wn.tank_name_list):
        ok |= nx.node_connected_component(g, src)
    return ok


def outage_hours(plan: Plan) -> dict[str, list[int]]:
    """Junctions cut off from every reservoir and tank, per hour."""
    wn = base_network()
    out = {}
    for h in range(SIM_HOURS):
        closed = {p for p, a, b in plan.closed if a <= h and (b is None or h < b)} | set(plan.field_state.closed)
        if not closed:
            continue
        ok = _sources_reachable(wn, closed)
        for j in wn.junction_name_list:
            if j not in ok:
                out.setdefault(j, []).append(h)
    return out


@lru_cache(maxsize=1)
def _base_pickle() -> bytes:
    return pickle.dumps(base_network())


def _plan_network(plan: Plan):
    """The network in the plan's field state with the desk's actions applied (no contaminant source)."""
    wn = pickle.loads(_base_pickle())      # a fresh copy, faster than deepcopy
    fs = plan.field_state
    if fs.demand:
        for j in wn.junction_name_list:
            ts = wn.get_node(j).demand_timeseries_list
            if ts and ts[0].base_value > 0:
                ts[0].base_value *= fs.mult(j)
    for p in fs.closed:
        wn.get_link(p).initial_status = LinkStatus.Closed
    outages = outage_hours(plan)
    for j, hours in outages.items():
        ts = wn.get_node(j).demand_timeseries_list
        if ts and ts[0].base_value > 0:
            pat = ts[0].pattern
            mult = [pat.at(h * 3600) if pat else 1.0 for h in range(SIM_HOURS)]
            for h in hours:
                mult[h] = 0.0
            name = f"out_{j}"
            wn.add_pattern(name, mult)
            ts[0].pattern_name = name
    for k, (j, h0, hrs) in enumerate(plan.flushes):
        mult = [1.0 if h0 <= h < h0 + hrs else 0.0 for h in range(SIM_HOURS)]
        wn.add_pattern(f"flush{k}", mult)
        wn.get_node(j).add_demand(FLUSH_GPM / GPM_PER_M3S, f"flush{k}")
    for k, (p, a, b) in enumerate(plan.closed):
        if p in fs.closed:              # already shut in the field; the desk's valve changes nothing
            continue
        link = wn.get_link(p)
        wn.add_control(f"close{k}", Control(SimTimeCondition(wn, "=", a * 3600),
                                            ControlAction(link, "status", LinkStatus.Closed)))
        if b is not None:
            wn.add_control(f"open{k}", Control(SimTimeCondition(wn, "=", b * 3600),
                                               ControlAction(link, "status", LinkStatus.Open)))
    for s0 in range(INJ_START[0], INJ_START[1] + 1):
        wn.add_pattern(f"inj{s0}", [1.0 if s0 <= h < s0 + INJ_HOURS else 0.0 for h in range(SIM_HOURS)])
    return wn, outages


def _drinking(outages, fs: FieldState) -> dict:
    """Hourly drinking demand (gpm) per junction with demand; zero while cut off."""
    juncs = list(base_network().junction_name_list)
    drink = {}
    for j in juncs:
        ts = base_network().get_node(j).demand_timeseries_list
        if not ts or ts[0].base_value <= 0:
            continue
        pat = ts[0].pattern
        cut = set(outages.get(j, ()))
        base = ts[0].base_value * GPM_PER_M3S * fs.mult(j)
        drink[j] = [0.0 if h in cut else base * (pat.at(h * 3600) if pat else 1.0)
                    for h in range(SIM_HOURS)]
    return drink


class Unsolvable(Exception):
    """EPANET cannot balance the network under this plan (e.g. a cut-off part with demand)."""


class Hydraulics:
    """Flows for one plan, solved once; contaminant runs reuse them (the contaminant
    does not change the flow). Each quality run is one source hypothesis."""

    def __init__(self, plan: Plan):
        wn, self.outages = _plan_network(plan)
        self.drink = _drinking(self.outages, plan.field_state)
        self._dir = tempfile.mkdtemp(prefix="water-")
        inp = os.path.join(self._dir, "p.inp")
        wntr.network.io.write_inpfile(wn, inp, units="GPM")
        self.en = toolkit.ENepanet()
        self.en.ENopen(inp, os.path.join(self._dir, "p.rpt"), os.path.join(self._dir, "p.bin"))
        try:
            self.en.ENsolveH()
        except wntr.epanet.exceptions.EpanetException as ex:
            self.close()
            raise Unsolvable(str(ex)) from ex
        self.en.ENsavehydfile(os.path.join(self._dir, "p.hyd"))
        self.en.ENusehydfile(os.path.join(self._dir, "p.hyd"))
        self.juncs = list(base_network().junction_name_list)
        self.jidx = {j: self.en.ENgetnodeindex(j) for j in self.juncs}
        idx = ctypes.c_int()
        self.pidx = {}
        for s0 in range(INJ_START[0], INJ_START[1] + 1):
            rc = self.en.ENlib.EN_getpatternindex(self.en._project, f"inj{s0}".encode(), ctypes.byref(idx))
            assert rc == 0, rc
            self.pidx[s0] = idx.value
        self._q: dict = {}

    def quality(self, node: str | None, start: int | None) -> dict:
        key = (node, start)
        if key in self._q:
            return self._q[key]
        en = self.en
        if node is not None:
            en.ENsetnodevalue(self.jidx[node], EN.SOURCETYPE, 1)          # MASS booster
            en.ENsetnodevalue(self.jidx[node], EN.SOURCEQUAL, INJ_RATE)    # mg/min in project units
            en.ENsetnodevalue(self.jidx[node], EN.SOURCEPAT, self.pidx[start])
        rows = []
        en.ENopenQ()
        en.ENinitQ(0)
        lib, ph, val, qcode = en.ENlib, en._project, ctypes.c_double(), ctypes.c_int(EN.QUALITY)
        idx = [ctypes.c_int(self.jidx[j]) for j in self.juncs]
        while True:
            t = en.ENrunQ()
            if t % 3600 == 0 and len(rows) == t // 3600 <= SIM_HOURS:
                row = []
                for i in idx:                       # raw C call: the toolkit wrapper costs ~5 us per value
                    lib.EN_getnodevalue(ph, i, qcode, ctypes.byref(val))
                    row.append(val.value)
                rows.append(row)
            if en.ENnextQ() <= 0:
                break
        en.ENcloseQ()
        out = {j: [r[k] for r in rows] for k, j in enumerate(self.juncs)}
        if node is not None:
            en.ENsetnodevalue(self.jidx[node], EN.SOURCEQUAL, 0.0)
        out = {j: np.asarray(v, dtype=np.float32) for j, v in out.items()}   # ~18 kB per source
        self._q[key] = out
        return out

    def stack(self, hyps: list) -> "np.ndarray":
        """Concentrations as an array [source, junction, hour 0..SIM_HOURS], junctions in self.juncs order."""
        return np.stack([np.stack([self.quality(*h)[j] for j in self.juncs]) for h in hyps])

    def drink_matrix(self) -> "np.ndarray":
        """Drinking demand in gpm as [junction, hour], zero for junctions without demand."""
        if not hasattr(self, "_D"):
            self._D = np.array([self.drink.get(j, [0.0] * SIM_HOURS) for j in self.juncs], dtype=np.float64)
        return self._D

    def close(self):
        try:
            self.en.ENclose()
        except Exception:
            pass


_HYD: "OrderedDict[tuple, Hydraulics]" = OrderedDict()
_HYD_MAX = 32   # candidate plans hold ~24 sources each; the base and current plans hold hundreds (~12 MB)


def solvable(plan: Plan) -> bool:
    try:
        hydraulics(plan)
        return True
    except Unsolvable:
        return False


def hydraulics(plan: Plan) -> Hydraulics:
    k = plan.flow().key()
    if k in _HYD:
        _HYD.move_to_end(k)
        return _HYD[k]
    h = Hydraulics(plan)
    _HYD[k] = h
    while len(_HYD) > _HYD_MAX:
        _HYD.popitem(last=False)[1].close()
    return h


def simulate(node: str | None, start: int | None, plan: Plan):
    """Hourly concentration (mg/L) and drinking demand (gpm) per junction, and outages."""
    h = hydraulics(plan)
    return h.quality(node, start), h.drink, h.outages


def simulate_full(node: str, start: int, plan: Plan) -> dict:
    """Slow path through WNTR's EpanetSimulator; only used to test the fast path."""
    wn, _ = _plan_network(plan)
    wn.add_source("inj", node, "MASS", INJ_RATE / 60.0 / 1e6, f"inj{start}")  # mg/min -> kg/s (WNTR is SI)
    with tempfile.TemporaryDirectory() as td:
        res = wntr.sim.EpanetSimulator(wn).run_sim(file_prefix=os.path.join(td, "s"))
    conc = res.node["quality"]
    return {j: [float(conc[j].iloc[h]) * 1000.0 for h in range(SIM_HOURS + 1)]  # kg/m3 -> mg/L
            for j in base_network().junction_name_list}


def loss(sc_node: str, sc_start: int, plan: Plan, from_hour: int) -> dict:
    c, drink, outages = simulate(sc_node, sc_start, plan)
    pop = population()
    exposure = 0.0
    for j, rate in drink.items():
        issued = plan.notices.get(j)
        for h in range(from_hour, SIM_HOURS):
            if issued is not None and h >= issued:
                continue
            exposure += rate[h] * 60 * L_PER_GAL * c[j][h]
    notice_ph = sum(pop[j] * max(0, SIM_HOURS - max(h, from_hour)) for j, h in plan.notices.items())
    outage_ph = sum(pop[j] * sum(1 for h in hs if h >= from_hour) for j, hs in outages.items())
    total = exposure * EXPOSURE_COST + notice_ph * NOTICE_COST + outage_ph * OUTAGE_COST
    return {"total": total, "exposure_mg": exposure, "notice_person_hours": notice_ph,
            "outage_person_hours": outage_ph}
