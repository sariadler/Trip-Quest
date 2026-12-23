# run17: generation budget spent, not submitted

- Code: checkpoint commit `f5fd82f`. Scenario `s3`, run with `--max-generations 8`.
- `technical_failure`: the 8-generation cap of the command was spent in round 3 (Traveler Advocate). 9 provider attempts (1 transient retry), 103,509 tokens. No output written. This is a budget stop, not a provider error and not an infeasibility conclusion.
- Finding: with a verified shared hotel in round 1, the orchestrator adopted an Advocate recommendation to move the group to `H-LON-2`, which has 18 steps against Dana's limit of 10. The engine rejected that candidate in round 2, so no hard violation reached a plan, but the run used its generations before converging. The later recommendation screening (`orchestrator/recommendations.py`) addresses this; it was verified with offline tests only.
- The files here are unedited, exactly as the run wrote them.
