# run7: technical failure, not submitted

- Code: checkpoint commit `970a0f6` (final improvement pass: candidate evaluation, dominance guard, accommodation cohesion review, personal-cap relief).
- All four scenarios ended as `technical_failure`: Gemini returned 429 RESOURCE_EXHAUSTED (free-tier rate limit) and once 503. No plan or trace was written. 24 logical generations, 45 provider attempts (21 transient retries).
- Cause on our side: the 429 wait is stated in the error body (`retryDelay`), which the client did not read, so it retried too early. Fixed in `c70f157`, used by `run8`–`run11`.
- The files here are unedited, exactly as the run wrote them.
