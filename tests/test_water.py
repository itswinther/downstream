import json

from water import env as E
from water import world as W


def test_same_seed_same_scenario():
    a, b = E.draw("dev:4"), E.draw("dev:4")
    assert (a[0].node, a[0].start, a[1]) == (b[0].node, b[0].start, b[1])


def test_fast_path_matches_full_simulator_with_actions():
    plan = W.Plan(closed=[("101", 10, None)], flushes=[("121", 12, 3)])
    fast = W.simulate("143", 5, plan)[0]
    full = W.simulate_full("143", 5, plan)
    assert max(abs(fast[j][h] - full[j][h]) for j in full for h in range(W.SIM_HOURS)) < 1e-3


def test_fast_path_matches_full_simulator_in_a_field_state():
    fs = W.FieldState(demand=(("NE", 1.4), ("SW", 0.7)), closed=("119",))
    plan = W.Plan(closed=[("119", 9, 11), ("101", 10, None)], field_state=fs)   # 119 is stuck: reopening it does nothing
    fast = W.simulate("143", 5, plan)[0]
    full = W.simulate_full("143", 5, plan)
    assert max(abs(fast[j][h] - full[j][h]) for j in full for h in range(W.SIM_HOURS)) < 1e-3
    nominal = W.simulate("143", 5, W.Plan(closed=[("101", 10, None)]))[0]
    assert max(abs(fast[j][h] - nominal[j][h]) for j in fast for h in range(W.SIM_HOURS)) > 1.0


def test_field_states_cut_nobody_off_and_vary():
    states = [E.field_state(f"dev:{i}") for i in range(30)]
    assert all(not W.outage_hours(W.Plan(field_state=fs)) for fs in states)
    assert {len(fs.closed) for fs in states} == {0, 1, 2}
    assert all(set(fs.closed) <= set(W.unverified_valves()) for fs in states)


def test_nothing_is_nothing_and_knowing_the_source_helps():
    for s in ("dev:0", "dev:1", "dev:2"):
        sc, a = E.draw(s)
        ln = E.nothing_loss(s)["total"]
        ep = E.Episode(s)
        ep.tools().get_status()
        assert E.agent_loss(ep)["total"] == ln
        c, drink, _ = W.simulate(sc.node, sc.start, W.Plan(field_state=sc.field_state))
        hit = {j: a for j in drink if max(c[j][a:]) > 0.1}
        assert W.loss(sc.node, sc.start, W.Plan(notices=hit, field_state=sc.field_state), a)["total"] < ln


def test_refusals_cost_nothing_and_notice_is_irreversible():
    ep = E.Episode("dev:3")
    t = ep.tools()
    hour = ep.now
    assert "error" in t.close_pipe("no-such-pipe")
    assert "error" in t.open_pipe("101")
    assert "error" in t.flush("10", 0) and "error" in t.flush("nope", 2)
    assert "error" in t.issue_notice(["nope"])
    assert "error" in t.advance(0) and "error" in t.advance(W.ADVANCE_MAX + 1)
    assert ep.now == hour and not ep.plan.closed and not ep.plan.notices
    j = next(iter(W.population()))
    t.issue_notice([j])
    assert t.issue_notice([j])["notified"] == []
    assert ep.plan.notices == {j: hour}


def test_crews_lab_budget_and_lab_delay():
    ep = E.Episode("dev:5")
    t = ep.tools()
    for _ in range(W.CREWS):
        assert "ready_hour" in t.grab_sample("10")
    assert "error" in t.grab_sample("10") and "error" in t.check_valve("101") and "error" in t.close_pipe("101")
    assert len(ep.samples) == W.CREWS and not ep.plan.closed
    assert all("result_mg_per_l" not in s for s in t.get_status()["samples"])
    t.advance(W.LAB_DELAY)
    assert all("result_mg_per_l" in s for s in t.get_status()["samples"])
    while len(ep.samples) < W.SAMPLE_BUDGET and not ep.over:
        assert "ready_hour" in t.grab_sample("10")
        if t.get_status()["crews_free_this_hour"] == 0:
            t.advance(1)
    assert "error" in t.grab_sample("10")
    ep = E.Episode("dev:5")
    t = ep.tools()
    t.grab_sample(max(W.population(), key=lambda j: ep.conc()[j][ep.now]))
    t.advance(W.LAB_DELAY)
    assert isinstance(json.loads(json.dumps(t.get_status()))["samples"][0]["result_mg_per_l"], float)


def _run(t, **kw):
    args = dict(source_node="", source_start=W.INJ_START[0], use_current_plan=True, closed=[], flushes=[],
                field_demand=[], field_closed=[], junctions=[])
    args.update(kw)
    return t.run_model(**args)


def test_model_runs_cost_time_and_never_use_the_real_field():
    ep = E.Episode("dev:7")             # dev:7 has a valve closed in the field
    assert ep._sc.field_state.closed
    t = ep.tools()
    hour = ep.now
    assert "error" in _run(t, source_node="nope") and ep.minute == hour * 60   # refusals cost nothing
    out = _run(t, source_node="143", source_start=5, junctions=["101"])
    assert ep.minute == hour * 60 + W.RUN_MINUTES and ep.model_runs == 1
    records = W.simulate("143", 5, W.Plan())[0]
    assert out["hourly_mg_per_l"]["101"] == [round(float(x), 3) for x in records["101"]]
    near = W.public_network()["pipes"][ep._sc.field_state.closed[0]]["from"]
    base = _run(t, source_node=near, source_start=5)
    hyp = _run(t, source_node=near, source_start=5, field_closed=list(ep._sc.field_state.closed))
    assert hyp["above_detection_limit"] != base["above_detection_limit"]      # a hypothesis is a different model
    assert ep.now == hour and 4 * W.RUN_MINUTES == 60
    _run(t)
    assert ep.now == hour + 1 and "field_state" not in json.dumps(out)


def test_valve_checks_and_seized_valves_report_the_field():
    ep = E.Episode("dev:7")
    t = ep.tools()
    stuck = ep._sc.field_state.closed[0]
    other = next(p for p in W.unverified_valves() if p not in ep._sc.field_state.closed)
    t.check_valve(stuck)
    t.check_valve(other)
    assert all("closed_in_field" not in c for c in t.get_status()["valve_checks"])
    t.advance(W.CHECK_DELAY)
    seen = {c["pipe"]: c["closed_in_field"] for c in t.get_status()["valve_checks"]}
    assert seen == {stuck: True, other: False}
    assert "crew_report" in t.close_pipe(stuck) and "crew_report" not in t.close_pipe(other)


def test_after_end_nothing_acts():
    ep = E.Episode("dev:6")
    t = ep.tools()
    t.end_response()
    assert "error" in t.issue_notice(["10"]) and not ep.plan.notices


def test_no_hidden_state_in_tool_results_or_the_public_module():
    ep = E.Episode("dev:7")
    t = ep.tools()
    outs = [t.get_status(), t.get_sensor_readings(), t.grab_sample("10"), t.advance(2), t.get_status()]
    for o in outs:
        text = json.dumps(o)
        for k in ('"node_injected"', '"start"', '"seed"', "sensor_noise", "sample_noise", "field_state", "demand"):
            assert k not in text
    src = open(W.__file__, encoding="utf-8").read()
    assert "def generate" not in src and "random" not in src and "SALT" not in src and "FIELD_" not in src


def test_brief_states_costs_and_rules():
    from water.brief import brief
    text = brief()
    assert str(W.NOTICE_COST) in text and str(W.OUTAGE_COST) in text and "Irreversible" in text
    assert all(s in text for s in W.SENSORS) and "get_records" in text
    assert str(E.FIELD_DEMAND_SIGMA) not in text and "0.3, 0.5" not in text   # error rates are learnt from records


def test_records_tool_returns_the_published_history():
    assert E.Episode("dev:0").tools().get_records()["surveys"] == W.records()




def test_reward_is_zero_for_doing_nothing_or_stopping_and_bounded():
    def nop(tools):
        tools.get_status()

    def stop_early(tools):
        tools.get_sensor_readings()
        tools.end_response()

    def notice_all(tools):
        pop = tools.get_network()["junctions"]
        tools.issue_notice([j for j, v in pop.items() if v["population"] > 0])

    for policy in (nop, stop_early):
        ep = E.Episode("dev:13")
        policy(ep.tools())
        assert E.reward(ep)["reward"] == 0.0
    ep = E.Episode("dev:93")                 # notice to everyone is far worse than nothing here
    notice_all(ep.tools())
    r = E.reward(ep)
    assert r["avoided"] < E.REWARD_FLOOR and r["reward"] == E.REWARD_FLOOR

def test_mcp_server_exposes_every_tool_and_its_log_replays_to_the_live_episode(tmp_path):
    import asyncio
    import os
    os.environ["STATE_PATH"] = str(tmp_path / "state.json")
    from water import mcp_server as S
    assert sorted(t.name for t in asyncio.run(S.mcp.list_tools())) == sorted(E.TOOL_NAMES)
    S._call("grab_sample", node="10")
    S._call("issue_notice", nodes=["10", "15"])
    S._call("advance", hours=2)
    st = json.loads((tmp_path / "state.json").read_text())
    assert E.reward(E.replay(st["seed"], st["calls"])) == E.reward(S.episode)
    assert st["salt_id"] == E.salt_id()

def test_changes_that_make_the_real_network_unsolvable_are_refused_and_never_score_zero():
    # found by the red team (docs/REDTEAM.md): closing every pipe on dev:9 reaches a closure EPANET cannot solve
    case = json.loads(open("tests/unsolvable_case.json", encoding="utf-8").read())
    ep = E.replay(case["seed"], case["calls"])
    t = ep.tools()
    before = (list(ep.plan.closed), t.get_status()["crews_free_this_hour"])
    out = E.call(t, case["refused"]["tool"], case["refused"]["args"])
    assert "operations refused" in out["error"]
    assert list(ep.plan.closed) == before[0]                 # nothing changed in the network...
    assert t.get_status()["crews_free_this_hour"] == before[1] - 1   # ...but the crew-hour is spent
    pipe = case["refused"]["args"]["pipe"]
    ep.plan.closed.append((pipe, ep.now, None))            # bypass the tools: grading floors it, never 0
    assert not W.solvable(ep.true_plan())
    assert E.reward(ep)["reward"] == E.REWARD_FLOOR
