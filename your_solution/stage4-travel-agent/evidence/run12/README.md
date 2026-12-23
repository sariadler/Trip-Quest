# run12: technical failure, not submitted

- Code: checkpoint commit `f5fd82f` (shared accommodation first). Scenario `s1`.
- `technical_failure`: Gemini returned 503 "high demand" on four consecutive attempts for the Traveler Advocate in round 3. 10 logical generations, 19 provider attempts (9 transient retries), 126,684 tokens, 92.6 s of model time. No output written.
- Before the failure the log shows the cohesion precedence working: round 1 kept the group in one hotel, round 2 split it for Noa's quiet hotel and was judged `worse`, round 3 returned to the shared hotel.
- The files here are unedited, exactly as the run wrote them.
