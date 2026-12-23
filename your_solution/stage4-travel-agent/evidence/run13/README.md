# run13: s1 submitted, s2 technical failure

- Code: checkpoint commit `f5fd82f` (shared accommodation first). Candidate files went to `yourProjectCode/candidate_outputs/run13/` first, never directly to `outputs/`.
- `s1`: feasible, 3 rounds, 10 logical generations, 16 provider attempts (6 transient retries), 145,335 tokens, 74.1 s of model time. All five travelers in `H-ETH-1`, 15,700 ₪, 8 activities per traveler, every wish met. Official validator passed (warning: no `veto` in the trace, because no candidate had a hard violation). **Promoted**: `outputs/trip_plan_s1.json` and `outputs/trace_s1.json` are byte-for-byte copies of the files in `s1/` (reasons in `travel-agent.md`, "Live runs").
- `s2`: `technical_failure`, 503 on four consecutive attempts for the Traveler Advocate. 4 logical generations, 7 attempts (3 retries), 28,471 tokens. No output written.
- The files here are unedited, exactly as the run wrote them.
