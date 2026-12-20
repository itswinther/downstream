# Why the agents lose, and how one of them wins

From the exact call logs of every run through the Harbor agent harness (Harbor + OpenCode over
MCP, on Modal), on the first 8 scenarios of the pre-registered hard set: Opus 5.5 at medium
effort (8) and high effort (4), GPT-6.2 Astra (8) and Gemini 4 Carbon at high thinking (8).
Each log is replayed hour by hour against the reference on the same scenario
(`evidence/failures.json`; scores from `evidence/harbor/three-models-kept8.json`
and `evidence/harbor/opus-high-vs-others-4.json`). Rewards are the share of the do-nothing harm
avoided; "vs reference" is the ratio of sums of harm avoided (reference 1, nothing 0).

## Three ways to play the same incident

The reference is a prepared desk: it warns, and does nothing else. In the alarm hour it issues
do-not-drink notices wherever the harm expected over every source still consistent with the
alarm outweighs a notice's cost. It does that in the alarm hour in 28 of the
28 runs below, never runs the model, takes no samples and touches no valve or hydrant.

| Model | Runs | vs reference [95 %] | Warned in the alarm hour / never | People the reference warned that the model also warned (median) | Model runs (median) | Flushes (median) | Runs with a pipe closed |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Opus 5.5 (medium) | 8 | 0.405 [0.163, 0.664] | 2 / 5 | 0% | 9 | 4 | 2 |
| Opus 5.5 (high) | 4 | 0.544 [0.313, 0.674] | 1 / 1 | 27% | 13 | 4 | 3 |
| GPT-6.2 Astra | 8 | 0.654 [0.411, 0.895] | 8 / 0 | 6% | 2 | 5 | 5 |
| Gemini 4 Carbon (high) | 8 | 1.002 [0.823, 1.104] | 7 / 1 | 1% | 18 | 8 | 6 |

1. **Opus searches instead of warning.** At medium effort it never warned anyone in
   5 of 8 runs; it took samples, ran the model and
   opened hydrants while the contamination reached taps. More thinking does not fix it: at high
   effort it scored lower on the same four scenarios (0.544 against 0.611), warned on time in
   one of four and never in one. Its own summaries count avoided notice costs as an achievement:
   - dev:17: "I issued no do-not-drink notices and closed no pipes, so the notice and outage parts of the loss are zero."
   - dev:2: "I ended the response at hour 24 with no do-not-drink notices and no customers cut off."
2. **GPT warns on time, but only where the alarm is.** It warned in the alarm hour in 8 of 8
   runs, but mostly at and next to the sensor that alarmed: a median of 6 % of the people the
   reference warned (from 0 % on dev:2 and dev:18 to 90 % on dev:9), and on dev:18 let 9.7 million mg reach taps against the
   reference's 0.8 million:
   - dev:18: "Do-not-drink notices covered 28 people for a total of 1,078 person-hours: 14 people at junction 35 from the hour‑8 alarm, and 14 at junction 203 from hour 11."
3. **Gemini changes where the water goes.** It warned at the alarm in 7 of 8 runs, but its
   score comes from hydraulics: 12 to 25 model runs per scenario, each re-running the model
   under its own plan, to time chains of hydrant flushes and temporary pipe closures that divert
   the plume away from people. On dev:17 and dev:18 it warned almost none of the people the
   reference warned (1 %) and still beat the reference:
   - dev:18: "Issued targeted do-not-drink notices on high-volume industrial sinks `35`, `203`, and `15` (42 people total; 0 residential notices needed), and temporarily closed chokepoint pipes `241` (`208–209`) and `204` (`184–205`) with zero customer outages (`cut_off_junctions_now = []`), completely shielding the Southeast zone and Tank 2 while diverting the plume out via `203` and `35`."

All three models score below the reference on dev:1 and dev:21. dev:21 is a small incident
(do-nothing harm 0.24 million against 5 to 12 million elsewhere) where warning anyone broadly
costs more than the harm; the reference itself scores -0.03 there.

## Every run

| Scenario | Model | Alarm hour | First notice | People the reference warned also warned | Model runs | Flushes | Pipes closed | Reward | Reference |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| dev:1 | Opus 5.5 (medium) | 11 | 11 | 88% | 5 | 0 | 0 | 0.273 | 0.619 |
| dev:1 | Opus 5.5 (high) | 11 | 13 | 39% | 10 | 5 | 0 | 0.119 | 0.619 |
| dev:1 | GPT-6.2 Astra | 11 | 11 | 45% | 5 | 5 | 1 | 0.299 | 0.619 |
| dev:1 | Gemini 4 Carbon (high) | 11 | 11 | 36% | 16 | 8 | 0 | 0.340 | 0.619 |
| dev:2 | Opus 5.5 (medium) | 8 | never | 0% | 14 | 5 | 1 | 0.299 | 0.554 |
| dev:2 | Opus 5.5 (high) | 8 | never | 0% | 16 | 4 | 1 | 0.284 | 0.554 |
| dev:2 | GPT-6.2 Astra | 8 | 8 | 0% | 2 | 5 | 1 | 0.471 | 0.554 |
| dev:2 | Gemini 4 Carbon (high) | 8 | never | 0% | 23 | 10 | 2 | 0.416 | 0.554 |
| dev:5 | Opus 5.5 (medium) | 7 | never | 0% | 19 | 10 | 0 | 0.257 | 0.631 |
| dev:5 | Opus 5.5 (high) | 7 | 10 | 16% | 14 | 4 | 1 | 0.358 | 0.631 |
| dev:5 | GPT-6.2 Astra | 7 | 7 | 12% | 2 | 7 | 1 | 0.675 | 0.631 |
| dev:5 | Gemini 4 Carbon (high) | 7 | 7 | 0% | 16 | 25 | 1 | 0.504 | 0.631 |
| dev:9 | Opus 5.5 (medium) | 6 | 6 | 86% | 6 | 0 | 0 | 0.621 | 0.738 |
| dev:9 | Opus 5.5 (high) | 6 | 6 | 58% | 12 | 1 | 3 | 0.514 | 0.738 |
| dev:9 | GPT-6.2 Astra | 6 | 6 | 90% | 2 | 6 | 2 | 0.658 | 0.738 |
| dev:9 | Gemini 4 Carbon (high) | 6 | 6 | 61% | 18 | 11 | 1 | 0.755 | 0.738 |
| dev:13 | Opus 5.5 (medium) | 7 | 9 | 66% | 11 | 1 | 1 | 0.485 | 0.783 |
| dev:13 | GPT-6.2 Astra | 7 | 7 | 61% | 2 | 5 | 0 | 0.702 | 0.783 |
| dev:13 | Gemini 4 Carbon (high) | 7 | 7 | 65% | 18 | 8 | 0 | 0.923 | 0.783 |
| dev:17 | Opus 5.5 (medium) | 11 | never | 0% | 10 | 6 | 0 | 0.074 | 0.620 |
| dev:17 | GPT-6.2 Astra | 11 | 11 | 1% | 4 | 5 | 1 | 0.254 | 0.620 |
| dev:17 | Gemini 4 Carbon (high) | 11 | 11 | 1% | 25 | 6 | 2 | 0.724 | 0.620 |
| dev:18 | Opus 5.5 (medium) | 8 | never | 0% | 6 | 11 | 0 | 0.017 | 0.857 |
| dev:18 | GPT-6.2 Astra | 8 | 8 | 0% | 3 | 4 | 0 | 0.220 | 0.857 |
| dev:18 | Gemini 4 Carbon (high) | 8 | 8 | 1% | 21 | 5 | 2 | 0.919 | 0.857 |
| dev:21 | Opus 5.5 (medium) | 13 | never | 0% | 8 | 4 | 0 | 0.339 | -0.030 |
| dev:21 | GPT-6.2 Astra | 13 | 13 | 0% | 3 | 2 | 0 | -1.000 | -0.030 |
| dev:21 | Gemini 4 Carbon (high) | 13 | 13 | 0% | 12 | 4 | 1 | -1.000 | -0.030 |

## Why this is a meaningful difficulty, not a trick

- **Everything needed is in the brief and the tools**: the cost of a notice and of exposure, the
  sensors' error rates, that notices are irreversible, the network and the records; the model is
  one call away, at 15 minutes of response time.
- **The winning moves are different, and both are real response practice.** Warning broadly
  while still unsure (the reference) and hydraulic containment planned with the model
  (Gemini) both beat searching for the source (Opus) and warning only at the sensor (GPT).
- **It is not an effort setting.** Opus at high effort did no better than at medium.
- **It is not the brief.** One line of advice ("you do not need to know the source to protect
  people") did not help Sonnet 5.5 (0.500 to 0.386; `evidence/v5.3-sonnet-checks.json`).
- **Preparation explains part of it.** Giving the reference's event library as a file closes
  about half of Opus's and Sonnet's gap (`evidence/v5.3-opus-library3.json`).
- **The reference is beatable, as a yardstick should be.** Gemini reaches it. A stronger
  reference was tried on training scenarios only (prepared flushing, a notice threshold); neither
  helped enough to adopt, because flushing pays only when the model is re-run under the desk's
  own plan, which a prepared desk does not do.
