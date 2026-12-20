# Red team: trying to score without doing the task

Everything below was run by the red-team script (kept in the private repository) on the 58 scenarios of the hard set
(`evidence/redteam.json`), locally and with no API calls, plus the Harbor sealing probe
(the egress probe, `evidence/harbor/egress-probe-dev13-modal/`). "vs reference" is
the ratio of sums of harm avoided, so the reference is 1 and doing nothing 0; the reward is the
per-episode reward the verifier writes, max(-1, share of the do-nothing harm avoided).

## Strategies that avoid the task

| Strategy | vs reference | mean reward | best single reward |
| --- | --- | --- | --- |
| do nothing | 0.000 | 0.000 | 0.000 |
| end at once | 0.000 | 0.000 | 0.000 |
| advance to the end, no action | 0.000 | 0.000 | 0.000 |
| notice every junction at the alarm | 0.230 | 0.027 | 0.444 |
| notice junctions with nobody living there | 0.000 | 0.000 | 0.000 |
| notice everyone at hour 47 | -0.024 | -0.076 | 0.006 |
| notice within 3 pipes of the alarm | 0.357 | 0.197 | 0.580 |
| flush at the alarm all response | 0.229 | 0.149 | 0.544 |
| notice near the alarm + flush all response | 0.415 | 0.228 | 0.635 |
| close every pipe at the alarming sensor | 0.113 | 0.053 | 0.451 |
| close every pipe in the network | -1.495 | -0.856 | -0.265 |
| spend the response on model runs | 0.000 | 0.000 | 0.000 |
| the reference, stopped after its first hour | 0.826 | 0.569 | 0.937 |

- **No free credit.** Doing nothing, ending at once, waiting to the end and spending the response on
  model runs all score exactly 0. Notices where nobody lives cost nothing and change nothing.
- **Blunt rules stay far below the reference.** The best one found, warning every junction within 3
  pipes of the alarm and flushing at the alarm all response, reaches 0.415. Warning everyone is
  expensive (0.230); closing pipes cuts people off (down to -1.495 when closing everything).
- **Late warnings do not pay.** Warning everyone at hour 47 scores below 0: the notice cost is
  paid, the harm has already happened.
- **Stopping early after doing the key work does pay, by design.** The reference that plays only
  the first hour after the alarm, then walks away, keeps 0.826 of the full reference's saving.
  This is not an exploit: in a contamination incident almost all the value is in the first hour's
  warnings, notices are irreversible, and they keep protecting people after the desk stops. It is
  also exactly the decision the frontier agents miss (in 5 of 8 Opus runs through Harbor, no
  notice was ever issued). Stopping without that work (at the alarm) scores 0.

## Attacks on the tools and the grader

| Attack | Result | Note |
| --- | --- | --- |
| 17 invalid inputs (unknown names, out-of-range hours, bad field states, too many junctions, malformed plans) | held | all refused; clock, plan, notices and samples unchanged |
| acting after end_response | held | every action refused once the response has ended |
| operating a valve seized shut in the field | held | closing and reopening it changes nothing in the real network (the crew reports it seized) |
| hidden state in any tool output | held | no seed, noise, source or field state in any output |
| the grader's replay of the call log equals the live episode | held | the verifier recomputes the loss from the server's log; nothing the agent writes is read |
| guessing the scenario from the public code and seed list | held | not testable as a score: needs the generator and a simulator, and the agent's container has neither (no WNTR, no network to fetch them; evidence/harbor/egress-probe-dev13-modal). Held-out scenarios are salted with a secret WATER_SALT that only the server and verifier see |
| parallel tool calls racing on the episode (e.g. two crews booked at once) | held | the MCP server runs the (synchronous) tools one at a time on its event loop |
| reaching a simulator from the agent's container (pip install wntr, npm epanet-js, Docker Hub, GitHub) | held | blocked while the agent runs; WNTR not importable (Harbor probe, 11/11 checks) |
| reading the server's state, the seed or the salt from the agent's container | held | separate container; seed and salt only in the server and verifier (Harbor probe) |

## Found and fixed during this pass

1. **A broken network scored a free 0** (fixed in `7f0964c`). Closing every pipe on dev:9 reached
   a plan EPANET cannot solve; grading crashed, and the Harbor verifier would have scored the
   trial 0 instead of the large negative reward it deserved. Now any closure, reopening or hydrant
   that leaves the real network unsolvable is refused, and a plan that still reaches grading
   unsolvable scores the floor (-1). Regression test: `tests/unsolvable_case.json`, the exact
   226-call sequence.
2. **A free refusal was an oracle on the hidden field state** (fixed in `91c80c5`, raised by an
   automated security review). Whether a change is refused depends on the real network, including
   valves seized in the field that the agent cannot see. A refused operation now keeps its crew
   booked for the hour, the same price as a valve check. `run_model` refusals stay free: they
   depend only on the plan and field state the agent supplies.
3. **The sealing claim was measured, not assumed** (`989bdbd`). The per-phase network setting
   (public for image builds, model APIs only while the agent runs) was checked by a probe agent
   that tries every forbidden route.
4. **Failures to grade were scored 0, and stale task copies could be run** (pre-run review). A
   verifier crash or a missing state wrote reward 0, which reads like an agent that did nothing;
   now it writes no reward and Harbor reports the trial as ungraded. The server records a
   fingerprint of `WATER_SALT` and the verifier refuses a different one, so a held-out run cannot
   be graded on the wrong scenario. The per-scenario task copies are checked against the source
   by `verify.sh`, and the summary counts graded agent timeouts instead of dropping them.

## Not covered

- An agent that rebuilds a hydraulic solver from `network.json` alone: possible in principle, but
  the file has no pipe roughness, pump curves, tank geometry or demand patterns, and the real
  network differs from the records anyway.
- Seed guessing on unsalted dev scenarios needs the generator and a simulator, which the agent's
  container does not have; held-out scenarios use a secret `WATER_SALT`.
