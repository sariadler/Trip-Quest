# run18: final controlled live evaluation (`s3` and `s4` submitted)

- Code: commit `d41efd6` (the current code), model `gemini-3.5-flash-lite`, no code or prompt changes during the run. Order `s4`, `s2`, `s3`, `s1`, each with its own `--max-generations`, total cap 80 generations and 30 minutes, written to `candidate_outputs/run18/` (not in Git) without `--overwrite-official`.
- Total: 44 logical generations, 61 provider attempts (17 transient retries), 585,765 tokens, 497.6 s of model time, about 9 minutes of wall time.

| Scenario | Outcome | Generations | Attempts (retries) | Tokens | Model time | Decision |
|---|---|---|---|---|---|---|
| `s4` | infeasible, 3 alternatives: Eilat 15,380 ₪, Athens 14,735 ₪, London 22,850 ₪ | 25 | 31 (6) | 350,357 | 218.0 s | **promoted** |
| `s2` | `technical_failure`: 503 on four attempts (Logistics, round 2), no output written | 6 | 12 (6) | 58,006 | 117.3 s | nothing to promote |
| `s3` | feasible, London, 25,180 ₪, whole group in `H-LON-3` | 5 | 7 (2) | 64,274 | 54.9 s | **promoted** |
| `s1` | feasible, Eilat, 15,750 ₪, whole group in `H-ETH-1` | 8 | 11 (3) | 113,128 | 107.4 s | not promoted (snorkeling four times, one 8-hour day; `run13/s1` kept) |

- Observed live for the first time: recommendation screening and owner routing (the Advocate's `H-LON-2` recommendation was rejected with `HOTEL_CANNOT_HOST_WHOLE_GROUP` in `s3` and in the `s4` London alternative; `A-ETH-03` and `A-LON-08` were rejected as blocked for Dana), overload waits of about 5, 15 and 30 s, `attempt_log` in every call record, `provider_usage` in every summary, and the classified failure summary (`s2`, `PROVIDER_FAILURE`). One Advocate review in `s4` was rejected by the existing contract check for omitting the 6,830 ₪ group overrun.
- Not observed: the adoption of an eligible recommendation. The orchestrator's prompts are not saved (only their length), so the content of its context cannot be shown from these files.
- Promotion (approved by the user): `outputs/trip_plan_s3.json`, `trace_s3.json`, `trip_plan_s4.json` and `trace_s4.json` are byte-for-byte copies of `s3/` and `s4/` here. Rationale and accepted losses: `../../EVALUATION.md`, "Final selection and rationale". READMEs of earlier runs describe the submission as it was when they were written.
- The files here are unedited, exactly as the run wrote them, except this README.
