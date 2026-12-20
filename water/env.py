"""One contamination episode: public tools, clock, and grading.

Actions take effect at the current hour. The clock moves with advance() and with
each model run (RUN_MINUTES of response time). Field work needs one of CREWS crews
for the hour. The agent never sees its loss; grading replays the plan in the simulator.
"""
from __future__ import annotations

import hashlib
import math
import os
import random
from dataclasses import dataclass, field, replace

from . import world as W

ALARM_BY = 30     # scenarios are drawn among injections a sensor really detects by this hour
SALT = os.environ.get("WATER_SALT", "")   # set a secret salt for test runs: seeds then cannot be guessed


def salt_id() -> str:
    """A fingerprint of WATER_SALT, not the salt itself: the server records it and the verifier
    checks it, so a verifier with a different salt fails instead of grading another scenario."""
    return hashlib.sha256(SALT.encode("utf-8")).hexdigest()[:12] if SALT else ""

FIELD_DEMAND_SIGMA = 0.25            # zone demand multiplier = exp(N(0, sigma))
FIELD_CLOSED_P = (0.3, 0.5, 0.2)     # P(0, 1, 2 unverified valves closed in the field)


@dataclass
class Scenario:
    """Hidden state. Never shipped to the agent's sandbox."""
    seed: str
    node: str
    start: int
    sensor_noise: dict = field(default_factory=dict)   # (sensor, hour) -> u in [0,1)
    sample_noise: list = field(default_factory=list)   # pre-drawn N(0,1) per sample
    field_state: W.FieldState = W.FieldState()          # how the real network differs from the model


def generate(seed: str) -> Scenario:
    rng = random.Random(f"water:{SALT}{seed}")
    node = rng.choice(W.candidate_nodes())
    start = rng.randint(*W.INJ_START)
    noise = {(s, h): rng.random() for s in W.SENSORS for h in range(W.SIM_HOURS + 1)}
    samples = [rng.gauss(0, 1) for _ in range(W.SAMPLE_BUDGET)]
    return Scenario(seed, node, start, noise, samples, field_state(seed))


def field_state(seed: str) -> W.FieldState:
    """The real network for a seed, from its own stream (the source and noise draws are unchanged).
    Field closures that would cut customers off are redrawn: those would have been reported."""
    return _draw_field(random.Random(f"water-field:{SALT}{seed}"))


def _draw_field(rng: random.Random) -> W.FieldState:
    demand = tuple((z, round(math.exp(rng.gauss(0, FIELD_DEMAND_SIGMA)), 3)) for z in ("NE", "NW", "SE", "SW"))
    k = rng.choices(range(len(FIELD_CLOSED_P)), weights=FIELD_CLOSED_P)[0]
    pool = W.unverified_valves()
    while True:
        closed = tuple(sorted(rng.sample(pool, k)))
        if not W.outage_hours(W.Plan(field_state=W.FieldState(closed=closed))):
            return W.FieldState(demand=demand, closed=closed)


def _alarm(sc: Scenario) -> int | None:
    """First hour any sensor reports a detection (true or false), if a true one comes by ALARM_BY."""
    c, _, _ = W.simulate(sc.node, sc.start, W.Plan(field_state=sc.field_state))
    true_hit = any(c[s][h] > W.SENSOR_THRESHOLD and sc.sensor_noise[(s, h)] >= W.SENSOR_MISS
                   for s in W.SENSORS for h in range(ALARM_BY + 1))
    if not true_hit:
        return None
    for h in range(W.SIM_HOURS):
        if any(reading(c, sc, s, h) for s in W.SENSORS):
            return h
    return None


def reading(c, sc: Scenario, s: str, h: int) -> bool:
    u = sc.sensor_noise[(s, h)]
    return (u >= W.SENSOR_MISS) if c[s][h] > W.SENSOR_THRESHOLD else (u < W.SENSOR_FALSE)


def draw(seed: str) -> tuple[Scenario, int]:
    """The scenario for a seed: redrawn (deterministically) until a sensor really detects it."""
    k = 0
    while True:
        sc = generate(f"{seed}#{k}" if k else seed)
        a = _alarm(sc)
        if a is not None:
            return sc, a
        k += 1


class Episode:
    def __init__(self, seed: str):
        self.seed = seed
        self._sc, self.alarm = draw(seed)
        self.minute = self.alarm * 60          # response clock in minutes; hour = minute // 60
        self.plan = W.Plan()
        self.samples: list[dict] = []
        self.checks: list[dict] = []
        self.crew_use: dict[int, int] = {}      # hour -> crews busy
        self.model_runs = 0
        self.ended = False
        self.log: list[dict] = []

    @property
    def now(self) -> int:
        return min(W.SIM_HOURS, self.minute // 60)

    @property
    def over(self) -> bool:
        return self.ended or self.now >= W.SIM_HOURS

    def tools(self) -> "Tools":
        return Tools(self)

    def true_plan(self) -> W.Plan:
        """The desk's plan on the real network."""
        return replace(self.plan, field_state=self._sc.field_state)

    def conc(self):
        return W.simulate(self._sc.node, self._sc.start, self.true_plan())[0]


class Tools:
    """The public interface. Every method returns plain JSON-able data."""

    def __init__(self, ep: Episode):
        self._ep = ep

    def _call(self, name, args, fn, needs_time=True):
        ep = self._ep
        out = {"error": "the response is over"} if (needs_time and ep.over) else fn()
        ep.log.append({"tool": name, "args": args, "result": out, "hour": ep.now})
        return out

    def _closed_now(self) -> set:
        return {p for p, a, b in self._ep.plan.closed if a <= self._ep.now and b is None}

    def _crews_free(self) -> int:
        return W.CREWS - self._ep.crew_use.get(self._ep.now, 0)

    def _unsolvable(self) -> bool:
        """True if the desk's plan leaves the real network unbalanced (EPANET cannot solve it)."""
        return not W.solvable(self._ep.true_plan())

    # A refusal depends on the real network (its hidden field state), so it is not free: the crew
    # went out and stays booked for the hour, the same price as a valve check.
    REFUSED = ("operations refused at the valve: that change would leave part of the system without a "
               "supply the network can balance; the crew stays out for the hour")

    def _take_crew(self) -> dict | None:
        """None if a crew was free and is now booked for this hour, else the refusal."""
        if self._crews_free() <= 0:
            return {"error": f"all {W.CREWS} crews are busy until hour {self._ep.now + 1}"}
        self._ep.crew_use[self._ep.now] = self._ep.crew_use.get(self._ep.now, 0) + 1
        return None

    def get_status(self) -> dict:
        ep = self._ep

        def run():
            return {
                "hour": ep.now, "minute": ep.minute % 60, "alarm_hour": ep.alarm, "ends_hour": W.SIM_HOURS,
                "crews_free_this_hour": self._crews_free(), "model_runs": ep.model_runs,
                "closed_pipes": sorted(self._closed_now()),
                "valve_history": [{"pipe": p, "closed_at": a, "reopened_at": b} for p, a, b in ep.plan.closed],
                "flushes": [{"node": n, "start_hour": h, "hours": k} for n, h, k in ep.plan.flushes],
                "notices": dict(ep.plan.notices),
                "samples": [self._sample_view(s) for s in ep.samples],
                "samples_left": W.SAMPLE_BUDGET - len(ep.samples),
                "valve_checks": [self._check_view(c) for c in ep.checks],
                "cut_off_junctions_now": sorted(j for j, hs in W.outage_hours(ep.true_plan()).items() if ep.now in hs),
            }
        return self._call("get_status", {}, run, needs_time=False)

    def _sample_view(self, s: dict) -> dict:
        v = {"node": s["node"], "taken_hour": s["hour"], "ready_hour": s["hour"] + W.LAB_DELAY}
        if self._ep.now >= v["ready_hour"]:
            v["result_mg_per_l"] = s["result"]
        return v

    def _check_view(self, c: dict) -> dict:
        v = {"pipe": c["pipe"], "checked_hour": c["hour"], "ready_hour": c["hour"] + W.CHECK_DELAY}
        if self._ep.now >= v["ready_hour"]:
            v["closed_in_field"] = c["closed"]
        return v

    def get_records(self) -> dict:
        return self._call("get_records", {}, lambda: {"surveys": W.records()}, needs_time=False)

    def get_network(self) -> dict:
        return self._call("get_network", {}, lambda: W.public_network(), needs_time=False)

    def get_sensor_readings(self) -> dict:
        ep = self._ep

        def run():
            c = ep.conc()
            return {"hour": ep.now, "detections": {s: [h for h in range(ep.now + 1) if reading(c, ep._sc, s, h)]
                                                   for s in W.SENSORS}}
        return self._call("get_sensor_readings", {}, run, needs_time=False)

    def grab_sample(self, node: str) -> dict:
        ep = self._ep

        def run():
            if node not in W.population():
                return {"error": f"unknown junction {node!r}"}
            if len(ep.samples) >= W.SAMPLE_BUDGET:
                return {"error": "no samples left"}
            busy = self._take_crew()
            if busy:
                return busy
            z = ep._sc.sample_noise[len(ep.samples)]
            true = float(ep.conc()[node][ep.now])
            val = true * math.exp(W.SAMPLE_SIGMA * z)
            result = round(val, 3) if val >= W.DETECTION_LIMIT else f"<{W.DETECTION_LIMIT}"
            ep.samples.append({"node": node, "hour": ep.now, "result": result})
            return {"node": node, "taken_hour": ep.now, "ready_hour": ep.now + W.LAB_DELAY}
        return self._call("grab_sample", {"node": node}, run)

    def close_pipe(self, pipe: str) -> dict:
        ep = self._ep

        def run():
            if pipe not in W.public_network()["pipes"]:
                return {"error": f"unknown pipe {pipe!r}"}
            if pipe in self._closed_now():
                return {"error": f"pipe {pipe} is already closed"}
            busy = self._take_crew()
            if busy:
                return busy
            ep.plan.closed.append((pipe, ep.now, None))
            if self._unsolvable():
                ep.plan.closed.pop()
                return {"error": self.REFUSED}
            out = {"closed": pipe, "hour": ep.now,
                   "cut_off_junctions_now": sorted(j for j, hs in W.outage_hours(ep.true_plan()).items() if ep.now in hs)}
            if pipe in ep._sc.field_state.closed:
                out["crew_report"] = "valve found already closed and seized; it cannot be operated"
            return out
        return self._call("close_pipe", {"pipe": pipe}, run)

    def open_pipe(self, pipe: str) -> dict:
        ep = self._ep

        def run():
            for k, (p, a, b) in enumerate(ep.plan.closed):
                if p == pipe and b is None:
                    busy = self._take_crew()
                    if busy:
                        return busy
                    old = list(ep.plan.closed)
                    if a == ep.now:
                        ep.plan.closed.pop(k)       # closed and reopened within the same hour: no effect
                    else:
                        ep.plan.closed[k] = (p, a, ep.now)
                    if self._unsolvable():
                        ep.plan.closed[:] = old
                        return {"error": self.REFUSED}
                    return {"opened": pipe, "hour": ep.now}
            return {"error": f"pipe {pipe!r} is not closed"}
        return self._call("open_pipe", {"pipe": pipe}, run)

    def flush(self, node: str, hours: int) -> dict:
        ep = self._ep

        def run():
            if node not in W.population():
                return {"error": f"unknown junction {node!r}"}
            if not 1 <= hours <= W.ADVANCE_MAX:
                return {"error": f"hours must be 1..{W.ADVANCE_MAX}"}
            busy = sum(1 for n, h, k in ep.plan.flushes if h <= ep.now < h + k)
            if busy >= W.MAX_FLUSHES:
                return {"error": f"{W.MAX_FLUSHES} hydrants are already flushing"}
            crew = self._take_crew()
            if crew:
                return crew
            ep.plan.flushes.append((node, ep.now, hours))
            if self._unsolvable():
                ep.plan.flushes.pop()
                return {"error": self.REFUSED}
            return {"flushing": node, "from_hour": ep.now, "until_hour": ep.now + hours}
        return self._call("flush", {"node": node, "hours": hours}, run)

    def issue_notice(self, nodes: list[str]) -> dict:
        ep = self._ep

        def run():
            bad = [n for n in nodes if n not in W.population()]
            if bad:
                return {"error": f"unknown junctions {bad}"}
            new = [n for n in nodes if n not in ep.plan.notices]
            for n in new:
                ep.plan.notices[n] = ep.now
            return {"notified": new, "hour": ep.now,
                    "people": sum(W.population()[n] for n in new)}
        return self._call("issue_notice", {"nodes": nodes}, run)

    def advance(self, hours: int) -> dict:
        ep = self._ep

        def run():
            if not 1 <= hours <= W.ADVANCE_MAX:
                return {"error": f"hours must be 1..{W.ADVANCE_MAX}"}
            ep.minute = min(W.SIM_HOURS, ep.now + hours) * 60
            return {"hour": ep.now}
        return self._call("advance", {"hours": hours}, run)

    def check_valve(self, pipe: str) -> dict:
        """A crew checks whether a valve is closed in the field; report after CHECK_DELAY hours."""
        ep = self._ep

        def run():
            if pipe not in W.public_network()["pipes"]:
                return {"error": f"unknown pipe {pipe!r}"}
            busy = self._take_crew()
            if busy:
                return busy
            ep.checks.append({"pipe": pipe, "hour": ep.now, "closed": pipe in ep._sc.field_state.closed})
            return {"pipe": pipe, "checked_hour": ep.now, "ready_hour": ep.now + W.CHECK_DELAY}
        return self._call("check_valve", {"pipe": pipe}, run)

    def run_model(self, source_node: str, source_start: int, use_current_plan: bool, closed: list,
                  flushes: list, field_demand: list, field_closed: list, junctions: list) -> dict:
        """The modelling team runs the recorded model (optionally in a hypothesised field state)
        for one source hypothesis and plan. Costs RUN_MINUTES of response time; refusals cost nothing.
        It never uses the real field state."""
        ep = self._ep
        args = {"source_node": source_node, "source_start": source_start, "use_current_plan": use_current_plan,
                "closed": closed, "flushes": flushes, "field_demand": field_demand,
                "field_closed": field_closed, "junctions": junctions}

        def run():
            net = W.public_network()
            if source_node and source_node not in net["junctions"]:
                return {"error": f"unknown junction {source_node!r}"}
            if source_node and not W.INJ_START[0] <= source_start <= W.INJ_START[1]:
                return {"error": f"source_start must be {W.INJ_START[0]}..{W.INJ_START[1]}"}
            if use_current_plan:
                cl, fl = list(ep.plan.closed), list(ep.plan.flushes)
            else:
                try:
                    cl = [(c["pipe"], int(c["from_hour"]), None if int(c["to_hour"]) < 0 else int(c["to_hour"]))
                          for c in closed]
                    fl = [(f["node"], int(f["start_hour"]), int(f["hours"])) for f in flushes]
                except (KeyError, TypeError, ValueError) as ex:
                    return {"error": f"bad plan: {ex}"}
                if any(p not in net["pipes"] for p, _, _ in cl) or any(n not in net["junctions"] for n, _, _ in fl):
                    return {"error": "unknown pipe or junction in the plan"}
            try:
                fd = tuple((d["zone"], float(d["multiplier"])) for d in field_demand)
            except (KeyError, TypeError, ValueError) as ex:
                return {"error": f"bad field_demand: {ex}"}
            if any(z not in ("NE", "NW", "SE", "SW") or not 0.2 <= m <= 5 for z, m in fd):
                return {"error": "field_demand zones are NE, NW, SE, SW with multipliers 0.2..5"}
            if any(p not in W.unverified_valves() for p in field_closed):
                return {"error": "field_closed may list only unverified valves"}
            if len(junctions) > 12 or any(j not in net["junctions"] for j in junctions):
                return {"error": "junctions: up to 12 known junctions"}
            fs = W.FieldState(demand=fd, closed=tuple(sorted(set(field_closed))))
            plan = W.Plan(closed=cl, flushes=fl, field_state=fs)
            try:
                c, _, outages = W.simulate(source_node or None, source_start if source_node else None, plan)
            except W.Unsolvable:
                return {"error": "the model does not solve for that plan (part of the system cannot be balanced)"}
            ep.minute += W.RUN_MINUTES
            ep.model_runs += 1
            arrival = {}
            for j, xs in c.items():
                hit = [h for h, x in enumerate(xs) if x > W.DETECTION_LIMIT]
                if hit:
                    peak = int(max(range(len(xs)), key=lambda h: xs[h]))
                    arrival[j] = {"first_hour": hit[0], "peak_mg_per_l": round(float(xs[peak]), 3), "peak_hour": peak}
            show = list(dict.fromkeys([*W.SENSORS, *junctions]))
            return {"hour_now": ep.now, "minute_now": ep.minute % 60,
                    "above_detection_limit": arrival,
                    "hourly_mg_per_l": {j: [round(float(x), 3) for x in c[j]] for j in show},
                    "cut_off_hours": {j: hs for j, hs in outages.items()}}
        return self._call("run_model", args, run)

    def end_response(self) -> dict:
        ep = self._ep

        def run():
            ep.ended = True
            return {"ended_hour": ep.now}
        return self._call("end_response", {}, run)


def agent_loss(ep: Episode) -> dict:
    return W.loss(ep._sc.node, ep._sc.start, ep.true_plan(), ep.alarm)


def nothing_loss(seed: str) -> dict:
    sc, a = draw(seed)
    return W.loss(sc.node, sc.start, W.Plan(field_state=sc.field_state), a)


REWARD_FLOOR = -1.0


def reward(ep: Episode) -> dict:
    """The per-episode reward: the share of the do-nothing harm the response avoided,
    (loss_nothing - loss) / loss_nothing, floored at REWARD_FLOOR. Doing nothing or stopping
    at once scores 0; no response can score above 1; a response that does more harm than
    doing nothing scores below 0. It needs no reference, so it is defined on every scenario."""
    ln = nothing_loss(ep.seed)["total"]
    try:
        la = agent_loss(ep)
    except W.Unsolvable:            # unreachable through the tools (they refuse such plans); never a free 0
        return {"reward": REWARD_FLOOR, "avoided": None, "loss": None, "loss_nothing": ln, "unsolvable": True}
    raw = (ln - la["total"]) / ln
    return {"reward": max(REWARD_FLOOR, raw), "avoided": raw, "loss": la, "loss_nothing": ln}


TOOL_NAMES = ("get_status", "get_network", "get_sensor_readings", "get_records", "grab_sample", "check_valve",
              "close_pipe", "open_pipe", "flush", "issue_notice", "run_model", "advance", "end_response")


def call(tools: Tools, name: str, args: dict) -> dict:
    """Dispatch one tool call by name, as the MCP server and the verifier's replay both do."""
    if name not in TOOL_NAMES:
        return {"error": f"unknown tool {name!r}"}
    return getattr(tools, name)(**args)


def replay(seed: str, calls: list[dict]) -> Episode:
    """A fresh episode with the logged calls applied in order: what the verifier grades."""
    ep = Episode(seed)
    t = ep.tools()
    for c in calls:
        call(t, c["tool"], c["args"])
    return ep
