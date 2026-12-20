<h1 align="center">Downstream</h1>

<p align="center">
  <b>An RL environment for one of a water utility's worst days</b><br/>
  <sub>Independent personal project · November 2026 · built solo with Claude Code · real EPA network, simulated with EPANET</sub>
</p>

<p align="center">
  <b>A contaminant is in the drinking water and a sensor has just alarmed. Who do you warn, which pipes do you close, and what do you find out first?</b><br/>
  <sub>alarm → sensors, field records, model runs, crews → notices, closures, flushes → replayed in the real network → share of the harm avoided</sub>
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/python-3.12-111?style=flat-square"/>
  <img alt="WNTR" src="https://img.shields.io/badge/WNTR-1.5.0-111?style=flat-square"/>
  <img alt="Harness" src="https://img.shields.io/badge/Harbor-on%20Modal-111?style=flat-square"/>
  <img alt="Tools" src="https://img.shields.io/badge/MCP-13%20tools-111?style=flat-square"/>
  <img alt="Tests" src="https://img.shields.io/badge/tests-16%20passing-19c37d?style=flat-square"/>
</p>

<p align="center">
  <img src="docs/media/hero.png" alt="Two maps of the same city's water network on scenario dev:2: the prepared reference desk on the left has warned 5,847 people; Claude Opus 5.5 on the right has warned nobody while 12,355 people drink contaminated water." width="100%"/>
</p>

---

## ▍The problem

When a contamination warning system alarms, a utility's response desk has hours, not days. It does not know where the contaminant went in or when, its hydraulic model is the utility's records and the records are wrong, running the model takes the modelling team's time, field crews are few, and a do-not-drink notice cannot be taken back. Every hour spent finding out is an hour the water keeps moving downstream.

Downstream puts an AI agent at that desk, on EPA's real Net3 network (92 junctions, two sources, three tanks, pumps on schedules), and measures how much of the harm it avoids against a reproducible reference. The agent gets what a desk engineer would get and nothing an engineer must work out: the network data, hourly sensor detections that miss and false-alarm, and 40 years of field surveys from which it has to learn how wrong the records are.

| Result | Value | Baseline | Source |
| --- | --- | --- | --- |
| Claude Opus 5.5 (medium effort), share of the reference's saving | **0.405** [0.163, 0.664] | reference 1.000 · do nothing 0.000 | [`evidence/harbor/three-models-kept8.json`](evidence/harbor/three-models-kept8.json) |
| GPT-6.2 Astra | **0.654** [0.411, 0.895] | below the reference on 7 of 8 | same |
| Gemini 4 Carbon (high thinking) | **1.002** [0.823, 1.104] | below the reference on 4 of 8 | same |
| Claude Opus 5.5 at high effort, first 4 scenarios | **0.544** [0.313, 0.674] | Opus medium 0.611 on the same 4 | [`evidence/harbor/opus-high-vs-others-4.json`](evidence/harbor/opus-high-vs-others-4.json) |
| A five-line rule: warn every junction within 3 pipes of the alarm | 0.388 | Opus 0.405 on the same 8 | [`evidence/harbor/opus-vs-rules-kept8.json`](evidence/harbor/opus-vs-rules-kept8.json) |
| Runs where Opus never warned anyone | **5 of 8** | the reference warns in the alarm hour in every run | [`evidence/failures.json`](evidence/failures.json) |

Ratio of sums of harm avoided over the first 8 scenarios of the pre-registered hard set, through the Harbor agent harness (OpenCode 1.19.5 over MCP, on Modal), 95 % bootstrap intervals over scenarios. One run per model and scenario.

## ▍Five minutes with it

1. **Watch it.** Open the replay in [`demo/site/`](demo/site/index.html): every desk's own logged tool calls replayed on the network, drawn as the city it models.
2. **Read how each model failed** in [`docs/FAILURES.md`](docs/FAILURES.md): every run replayed hour by hour against the reference.
3. **See how the reward was attacked** in [`docs/REDTEAM.md`](docs/REDTEAM.md): 13 strategies and 9 attacks, two weaknesses found and fixed.
4. **Read the rules** in [`water/world.py`](water/world.py) and the episode in [`water/env.py`](water/env.py).
5. **Run the checks:** `./verify.sh` prints PASS or FAIL, with no keys and no API calls.

**Three models, three ways to play:**

- **Opus searches instead of warning.** In 5 of 8 runs it never issued a notice; it took samples, ran the model and opened hydrants while the contamination reached taps. More thinking did not help (0.544 at high effort against 0.611 on the same four).
- **GPT warns on time, but only where the alarm is.** It warned in the alarm hour in all 8 runs, but mostly next to the sensor: a median of 6 % of the people the reference warned.
- **Gemini changes where the water goes.** It re-ran the model under its own plan 12 to 25 times per scenario to time hydrant flushes and temporary closures that divert the plume, and beat the reference on 4 scenarios.

## ▍The pipeline at a glance

```mermaid
flowchart LR
    classDef input fill:#0b0f0e,stroke:#19c37d,color:#e8f3ec,stroke-width:1.5px
    classDef stage fill:#ffffff,stroke:#111,color:#111,stroke-width:1px
    classDef model fill:#111,stroke:#111,color:#fff,stroke-width:1px
    classDef output fill:#19c37d,stroke:#0b3d31,color:#04120d,stroke-width:1.5px

    IN[("Seed<br/>source, start hour, field state<br/>hidden from the agent")]:::input

    subgraph S1["01 · THE ALARM"]
      direction TB
      A1["Contaminant injected at 1 of 644<br/>possible sources"]:::stage
      A2["6 sensors, hourly<br/>misses and false alarms"]:::stage
      A1 --> A2
    end

    subgraph S2["02 · THE DESK"]
      direction TB
      B1["Agent reads sensors, network<br/>and 40 field surveys"]:::model
      B2["Warn · sample · run the model<br/>close · flush · wait"]:::model
      B1 --> B2
    end

    subgraph S3["03 · THE REAL NETWORK"]
      direction TB
      C1["Records' model in the hidden<br/>field state: demand error, shut valves"]:::stage
      C2["EPANET, hour by hour<br/>to hour 48"]:::stage
      C1 --> C2
    end

    subgraph S4["04 · GRADING"]
      direction TB
      D1["Replay the call log<br/>in a fresh episode"]:::stage
      D2["mg drunk × 1 + notice person-hours × 4<br/>+ hours without water × 8"]:::stage
      D1 --> D2
    end

    IN --> S1 --> S2 --> S3 --> S4
    S4 --> OUT{{"reward = max(-1, share of the<br/>do-nothing harm avoided)"}}:::output
```

| Stage | Method | What it decides |
| --- | --- | --- |
| **The alarm** | seeded scenario; under a secret `WATER_SALT` for held-out runs | where and when, and how wrong the records are |
| **The desk** | any model through MCP; a Python sandbox with numpy, scipy and networkx but no simulator | who to warn and what to find out first |
| **The real network** | WNTR 1.5.0 running EPANET on Net3 | where the contamination really goes under the desk's actions |
| **Grading** | a separate verifier replaying the logged calls | the reward; a failure to grade writes no reward, never a silent 0 |

| Tool | Cost |
| --- | --- |
| `issue_notice(junctions)` | do-not-drink from now to the end; irreversible |
| `run_model(source, plan, field state)` | the modelling team runs the records' model for one hypothesised source: **15 minutes of response time** |
| `grab_sample(junction)` | one of **2 crews** for the hour; lab result after 2 hours |
| `check_valve(pipe)` | one crew for the hour; report after 1 hour |
| `close_pipe` / `open_pipe` / `flush` | one crew for the hour |
| `advance(hours)`, `end_response()` | time passes; the plume keeps moving |

---

## ▍The demo

The replay opens before the alarm and plays the hours forward. Nothing is simulated in the browser: every map is a desk's own logged tool calls replayed through `water/`, and every number on the page comes from the evidence files.

<table>
<tr>
<td width="50%"><img src="docs/media/00-before-alarm.png" alt="The replay before the alarm: the same city twice, the injection point marked, nobody warned yet."/><br/><sub><b>00 · BEFORE THE ALARM.</b> The injection point is marked for the viewer, hidden from both desks. Pick a scenario and a model.</sub></td>
<td width="50%"><img src="docs/media/hero.png" alt="Mid-incident on dev:2: the reference has warned 5,847 people, Opus has warned nobody."/><br/><sub><b>01 · HOURS LATER, ON DEV:2.</b> The reference has warned 5,847 people. Opus 5.5 has warned nobody, and 12,355 people are drinking contaminated water.</sub></td>
</tr>
</table>

**Controls:** play and pause, drag the hour, pick a scenario, switch between models.

---

## ▍Architecture

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/media/architecture-dark.svg">
  <img src="docs/media/architecture.svg" width="1200" alt="The agent's container calls the environment's tools over MCP; the environment holds the hidden scenario and logs every call; a separate verifier replays the log in the real network and writes the reward.">
</picture>

The hidden episode runs in its own service and logs every tool call. A separate verifier replays the log through a fresh episode in the real network and writes the reward. While the agent runs, its container can reach only model APIs: no pip, npm, Docker Hub or GitHub, and no simulator, seed or salt (11 of 11 checks in the egress probe).

**Reward integrity**

| Attack or shortcut | What happens | Result |
| --- | --- | --- |
| **Do nothing, stop at once, wait to the end** | scored exactly 0, checked in the tests | ✅ 0.000 |
| **Warn everyone at once** | protects people but pays every notice | ✅ 0.230 of the reference on the hard set |
| **Warn everyone at the last hour** | the harm is already done, the notices still cost | ✅ below 0 |
| **Close every pipe** | reached a network EPANET cannot solve, which crashed the grader into a free 0 | ✅ fixed: refused, crew-hour still spent, floored at -1 |
| **Probe hidden state through refusals** | refusals were free and told the agent which valves were shut | ✅ fixed: a refusal books the crew |
| **Grade under the wrong salt** | the server records a fingerprint of `WATER_SALT` | ✅ the verifier refuses to grade |
| **Stop after the first hour** | keeps 0.826 of the reference's saving | ⚠️ by design: almost all the value is in the first warnings |

---

## ▍Run it

Requirements: [uv](https://docs.astral.sh/uv/) and Python 3.12.

```sh
git clone https://github.com/itswinther/downstream && cd downstream
./verify.sh                          # 16 tests, the brief, the diagram; no API calls
uv run python -m water.brief         # exactly what the agent is told
```

Play an episode by hand:

```python
from water import env as E

ep = E.Episode("dev:13")
t = ep.tools()
print(t.get_sensor_readings())       # which sensors have detected something
t.issue_notice(["247"])              # warn at the alarming sensor; irreversible
t.advance(2)
print(E.reward(ep))                  # replayed in the real network
```

**No key needed.** Agent runs need a model API key and the Harbor task, which stay in the private repository.

### Tests

```sh
uv run pytest -q                     # 16 tests
```

They cover the simulator's fast path against the full one, field states, crews, the lab's delay and budget, model runs that never use the real field, irreversible notices, that no tool output carries hidden state, the reward's bounds, and the MCP server's log replaying to the live episode.

---

## ▍Repository map

```
downstream/
├── water/               the environment: rules and simulator, episode and tools, brief, MCP server
├── tests/               16 tests, no network or keys
├── demo/site/           the replay, static: open index.html
├── evidence/            the measured results behind every number here
└── docs/                failure analysis, red team, architecture diagram
```

| Doc | |
| --- | --- |
| [docs/FAILURES.md](docs/FAILURES.md) | Every run replayed hour by hour against the reference: how each model played |
| [docs/REDTEAM.md](docs/REDTEAM.md) | 13 strategies and 9 attacks on the tools, grader and sandbox |
| [docs/diagrams/](docs/diagrams/) | The architecture diagram's spec; `python docs/diagrams/architecture.py docs/diagrams/architecture.json docs/media` redraws it |

---

## ▍What this is, and isn't

We'd rather be precise than impressive.

- **This is a public cut of a private repository.** Left out on purpose: the reference policy and its tuning, the oracle, the agent runner and the Harbor task files, the hard-set seed lists, the shortcut ladder's raw rows, and the raw model transcripts (the replay shows each model's tool calls and its closing summary, nothing more). The results above are summaries of those runs.
- **The reference** is a prepared desk: before the incident it ran the model once for every possible source (an event library, as utilities build for warning systems), and during the response it keeps an exact posterior over the 644 sources and warns a junction once the expected harm there outweighs the notice's cost. How it reads evidence was chosen on 30 training scenarios, never dev or test. It is a yardstick, not a ceiling: it closes no valves and opens no hydrants, it does worse than doing nothing on 6 of 100 dev scenarios, and Gemini beats it on 4 of 8.
- **Small samples.** One run per model and scenario on 8 dev scenarios (4 for Opus at high effort), so the intervals are wide.
- **No held-out test scenarios have been run yet.** They are drawn under a secret salt only once the environment is frozen, so their seeds cannot be guessed from this code.
- **The gap is per model, not universal.** Opus and GPT fall well short; Gemini reaches the reference.
- **Effort settings differ by provider.** OpenCode sends no effort for Claude (API default, medium for Opus 5.5) or GPT, and high thinking for Gemini.
- **Cost weights are a choice, and the result holds across them.** Under 7 settings Opus stays at 0.26 to 0.41 of the reference ([`evidence/sensitivity.jsonl`](evidence/sensitivity.jsonl)). With notices 4× cheaper, warning everyone reaches 0.907 and the task stops being hard, as it would in reality if warnings were free.
- **The contamination is simplified:** one injection of known rate and duration, no decay, harm linear in mg, full compliance with notices.

**How it got here.** Seven earlier versions were stopped because Opus matched or beat an exact reference: whenever the world was fully written down, the agent could compute what the reference computed (Opus 1.04 of the reference with an exact simulator in its sandbox, 0.94 with hidden model error). The gap appeared only once running the model cost time and field information cost crews.

## ▍Credits

| | |
| --- | --- |
| Network | EPANET and the Net3 example network, US EPA |
| Simulation | [WNTR](https://github.com/USEPA/WNTR) 1.5.0, Sandia National Laboratories and US EPA (Revised BSD) |
| Harness | Harbor, OpenCode 1.19.5, Modal |
| Models | Claude Opus 5.5 and Sonnet 5.5 (Anthropic API), GPT-6.2 Astra (OpenAI API), Gemini 4 Carbon (Gemini API), all through OpenCode |

<p align="center"><sub>Built solo by Karl Lindblom, November 2026, with Claude Code. Not affiliated with any company, hackathon or competition.</sub></p>
