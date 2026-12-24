# run19: human-evaluation improvement pass

One live execution per scenario, order `s2`, `s1`, `s3`, `s4`. Model `gemini-3.5-flash-lite`. Candidates were written to `yourProjectCode/candidate_outputs/run19/`. Official outputs were not overwritten.

| Scenario | Outcome | Generations | Attempts | Tokens | Model time |
| --- | --- | --- | --- | --- | --- |
| `s2` | feasible, Eilat, shared `H-ETH-1`, 15,375 | 5 | 8 | 70,447 | 49.7 s |
| `s1` | feasible, Eilat, shared `H-ETH-1`, 18,150 | 10 | 13 | 196,245 | 55.2 s |
| `s3` | feasible, Eilat, shared `H-ETH-1`, 17,305 | 10 | 14 | 195,784 | 87.8 s |
| `s4` | infeasible, 3 alternatives | 26 | 28 | 457,465 | 109.8 s |

Total: 51 logical generations, about 6 minutes of wall time from 17:37 to 17:43 local time. The measured comparison is in `../../HUMAN_EVALUATION.md`. After validation, `s2` was promoted as a byte-for-byte copy of `s2/trip_plan_s2.json` and `s2/trace_s2.json`. `s1`, `s3` and `s4` remain unsubmitted evidence.
