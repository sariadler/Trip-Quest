# Developer-led human evaluation and product policy

This note records a qualitative review by the project developer. It is not an independent panel, and it does not invent numerical human ratings.

## Initial findings

The submitted plans were reviewed in the user interface. Deterministic validation did not catch these quality concerns:

- Long transportation was selected even when a valid faster option existed and the budget could absorb it.
- The group was split across hotels of substantially different quality when a shared hotel was available.
- Some travel days contain unexplained gaps of five to seven hours while compatible activities remain.
- Some activities are repeated without a stated reason.
- Activity catalog notes may state scheduling facts that the structured fields do not encode.
- The developer wants Shabbat preserved as rest by default, even when no traveler asked for it.

These are product-review findings. They are not new official challenge requirements.

## Architecture of this pass

Python still computes costs, windows, eligibility, and hard-constraint checks. The four existing agents still choose among valid options. There is no weighted score and no rule that forces the cheapest ticket, a transport mode, a hotel ID, or a destination.

## Shabbat product policy

The supplied package states that there are no flights or buses in Israel on Saturday, that places whose `days` omit `sat` are closed, and that many places close early on Friday. It does not give candle-lighting or Havdalah times, and no traveler has a religious-observance field.

Because exact religious times are unavailable, the product uses a conservative scheduling window for the supported March dates and destinations:

- Friday from 15:00: preparation, no group activity.
- Saturday until 20:00: rest, no group activity.
- From Saturday 20:00: planned activities may resume if the place is open.

These clocks are a product window. They are not claimed to be halachically accurate. Lodging continues through Shabbat. Official feasibility screening ignores this policy. A product-policy conflict is not reported as official scenario infeasibility.

## Catalog notes

Activity notes are shown to the agents as untrusted text. The only note in the package that states one departure clock is the Eilat jeep tour: `יציאה אחת ביום, 08:00`. The official validator checks the structured duration, days, and hours, not that sentence. A start other than 08:00 is recorded as a non-blocking observation. The planner does not force the jeep onto 08:00, because the note is not an official scheduling rule.

## Comparison method

The frozen submission in `your_solution/outputs/` is the baseline. A new live candidate is compared only with measured facts from the plan and the package:

- transport ride time, buffers, transfer, and usable destination time
- hotel stars, quiet flag, and whether the group shares a hotel
- distinct activities and repeated activity IDs
- daytime gaps of at least 180 minutes
- activities per traveler
- group activities inside the product Shabbat window
- group and personal budget headroom
- unmet wishes
- whether material choices are explained in notes or tradeoffs

A quality concern is not treated as an official validation failure.

## Recorded comparison: previous submission versus `run19`

`run19` is one live execution per scenario, in the order `s2`, `s1`, `s3`, `s4`. The comparison below was measured against the submission that existed before this release: `run13` (`s1`), `run4` (`s2`) and `run18` (`s3`, `s4`). After the official and independent checks passed, `run19/s2` was promoted byte-for-byte. `run19/s1`, `run19/s3` and `run19/s4` remain candidates.

Recorded logistics reasoning in `run19` did compare some alternatives. In `s3` the Logistics Agent wrote that the bus was chosen over flights to preserve budget headroom, despite the 300-minute ride and the 30-minute buffer. In `s4` London it wrote that the afternoon flights balanced cost and schedule against the morning alternatives. The previous Eilat submissions (`run13`, `run4`, and the `run18` `s4` Eilat alternative) record bus selection, but their logistics notes do not record a flight-versus-bus comparison. Previous `s2` lodging is identical to the verified quiet reference package: Noa and Dana in `H-ETH-1`, the other three in `H-ETH-3`. The recorded note explains quiet lodging and Dana's step limit; it does not explain the split.

Transport time below is the ride only. The Eilat bus ride is 300 minutes each way. The morning and evening Eilat flights are 55 minutes each way.

| Plan | Transport | Lodging | Repetition | Gaps of 180+ min | Participation | Shabbat window | Total | Remaining group budget |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| previous submitted `s1` (`run13`, still submitted) | bus / bus | `H-ETH-1`, all five | `A-ETH-01` x2, `A-ETH-08` x2 | 300 and 450 | 8 each | none | 15,700 | 22,300 |
| `run19` `s1` | bus / bus | `H-ETH-1`, all five | `A-ETH-06` x4 | 270 and 390 | 12 each | none | 18,150 | 19,850 |
| previous submitted `s2` (`run4`) | bus / bus | `H-ETH-1` (4 stars) and `H-ETH-3` (2 stars) | `A-ETH-01` x3, `A-ETH-06` x3 | 570 | 10 each | Saturday `A-ETH-01` 08:30-11:30 | 12,995 | 4,505 |
| submitted `s2` (`run19`) | bus / bus | `H-ETH-1`, all five | `A-ETH-06` x2 | 180 | 7 each | none; Saturday starts at 20:30 | 15,375 | 2,125 |
| previous submitted `s3` (`run18`, still submitted) | London flights | `H-LON-3`, all five | none | 390 | 7 each | none | 25,180 | 4,820 |
| `run19` `s3` | bus / bus | `H-ETH-1`, all five | `A-ETH-08` x2 | 240 and 390 | Dana 9, Itai 8, others 10 | none | 17,305 | 12,695 |
| previous submitted `s4` Eilat (`run18`, still submitted) | bus / bus | `H-ETH-1` | `A-ETH-01` x2 | 300 and 480 | Dana 7, others 8 | none | 15,380 | 1,620 |
| `run19` `s4` Eilat | bus / bus | `H-ETH-2` | `A-ETH-01` x2, `A-ETH-06` x2 | 390 and 360 | Itai 10, Dana 11, others 12 | none | 16,130 | 870 |
| previous submitted `s4` Athens (`run18`, still submitted) | same flights | `H-ATH-2` | `A-ATH-03` x4 | none | Dana 4, others 8 | none | 14,735 | 2,265 |
| `run19` `s4` Athens | same flights | `H-ATH-2` | none | 330 | Dana 5, others 7 | none | 16,810 | 190 |
| previous submitted `s4` London (`run18`, still submitted) | same flights | `H-LON-3` | `A-LON-04` x3 | none | Dana 7, others 8 | none | 22,850 | -5,850 |
| `run19` `s4` London | same flights | `H-LON-3` | `A-LON-04` x2 | 390 | 8 each | none | 25,180 | -8,180 |

Checked substitutions, not new model runs:

- On `run19` `s1`, replacing the buses with `T-ETH-F1` and `T-ETH-R2` keeps the same itinerary valid at 19,750. The faster option was affordable, and the candidate still used the bus.
- On `run19` `s2`, the same flight substitution raises Ran to 3,275, above the 3,200 personal cap.
- On `run19` `s3`, the same flight substitution stays valid at 18,905.
- On the `run19` `s4` Eilat alternative, the same flight substitution raises the group total to 17,730, above 17,000.

`s1` and `s2` `run19` plans have empty `tradeoffs`. The bus choice is explained only in the logistics model response, and that explanation does not compare ride time with the flight. On `s2` the bus remains the affordable option under Ran's personal cap.

The official validator accepts all four `run19` candidate files. `s1`, `s2` and `s3` warn that the feasible trace has no `veto`. The jeep departure sentence is catalog text. The official activity checks are duration, days and hours. A 09:00 start is therefore officially valid, and the product records it as a non-blocking observation.

## Selection after the review

The developer-led review did not assign scores. The measured outcomes used for this release are the table above, the official validator, the independent checks, shared accommodation, personal budgets, traveler participation, wishes, the Shabbat product policy and trace integrity. `run19/s2` passed those checks and was promoted. The other `run19` files were not promoted: `s1` repeats `A-ETH-06` four times and still uses the bus although a faster flight pair was affordable; `s3` returns to Eilat and repeats `A-ETH-08`; `s4` keeps weaker budget headroom and, in Eilat, a hotel that is not the previous shared `H-ETH-1`.
