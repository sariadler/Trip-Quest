# Stage 1 baseline evidence

This folder stores the original single-agent responses.

It is separate from the final submission outputs in `your_solution/outputs/`.

For each executed scenario, the runner writes:

- `assembled_prompt.txt`: the exact prompt sent to Gemini
- `raw_response.txt`: the original model response, unmodified
- `run_metadata.json`: scenario, model name, and timestamp

Existing evidence files are never overwritten. If a rerun is needed, move the old folder aside first.

Stored runs (one generation request each, model `gemini-3.5-flash-lite`, 2026-12-19):

- `s2/`: original single-agent response for scenario `s2`
- `s3/`: original single-agent response for scenario `s3`

These files are the unmodified originals. The analysis of their failures is in `../failure-log.md`.
