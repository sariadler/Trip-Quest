# Stage 1 failure log

This log records genuine failures from the original single-agent baseline runs. The responses were not corrected or regenerated.

Evidence files:

- `your_solution/stage1-single-agent/baseline_evidence/s2/raw_response.txt`
- `your_solution/stage1-single-agent/baseline_evidence/s3/raw_response.txt`

Important distinction: the baseline's `infeasible` reasoning is incorrect in both runs. That does **not** prove that `s2` or `s3` is feasible. No complete verified solution is claimed here.

## Failure 1: Incorrect infeasibility reasoning

- **Scenario and alternative:** `s2` top-level plan; `s3` top-level plan
- **Failure category:** unsupported assumption / unsupported infeasibility conclusion
- **What happened:** Both runs returned `status: "infeasible"` using passport and destination reasoning that does not match the supplied rules.
- **Exact evidence from the original model response:**

  `s2`:
  > תוקף הדרכון של יעל פג ב-20 במאי 2027, ולכן אינו תקף ליעדים בחו"ל (אתונה ולונדון דורשות תוקף עתידי, ואילת אינה מאפשרת חריגה מכלל הדרכון הבסיסי בתוכנית הסגורה ללא שחרור נדרש)

  `s3`:
  > תוקף הדרכון של יעל פג ב-20.05.2027, ולכן אינו עומד בכלל תוקף הדרכון הנדרש ליעדים הבינלאומיים (לונדון: תוקף עד סוף השהות; אתונה: 3 חודשים לאחר היציאה) ואינו מאפשר נסיעה לחו"ל; לחלופין, ביעד אילת הדרכון אינו מהווה מכשול אך נדרשת שהות מלאה ביעד כאשר יעל נוסעת, או לחלופין יעל אינה יכולה לנסוע בכלל

  `s3` also treated Eilat as if it required relaxing a hard rule:
  > `"relaxes": ["abroad_only"]`

- **Expected behavior:** Apply each destination's passport rule separately. Do not declare the whole scenario infeasible unless every allowed destination is actually blocked. Do not relax `abroad_only` when the scenario does not require it.
- **Actual behavior:** The agent treated London as closed to Yael, treated Eilat as if it had a passport problem or an `abroad_only` conflict, and concluded that both scenarios were infeasible.
- **Supporting evidence from the supplied data or rules:**
  - Yael's passport expires on `2027-05-20`.
  - `s2` ends on `2027-03-15`; `s3` ends on `2027-03-25`.
  - London requires a passport valid through the stay. Yael meets that rule for both trips.
  - Athens requires 3 months of validity after departure. That rule blocks Yael for Athens, not for every abroad destination.
  - Eilat has `"passport": null`.
  - Both `s2` and `s3` have `"abroad_only": false`, and both allow `ETH`.
- **Severity:** critical
- **Possible root cause (hypothesis):** The model mixed the Schengen rule with the UK rule, then generalized one blocked destination into a blocked scenario.
- **Engineering lesson:** Passport and destination checks should be deterministic and destination-specific. A later system should not accept an `infeasible` claim until each allowed destination has been checked against the actual rules.

## Failure 2: Closed activity on Saturday

- **Scenario and alternative:** `s2`, alternative 1 (`ETH`)
- **Failure category:** hard constraint violation
- **What happened:** The plan scheduled a restaurant that is closed on Saturday.
- **Exact evidence from the original model response:**
  > `"date": "2027-03-13"`
  >
  > `"activity_id": "A-ETH-06"`
  >
  > `"start": "12:30"`
  >
  > `"end": "14:00"`
- **Expected behavior:** Do not schedule `A-ETH-06` on Saturday.
- **Actual behavior:** All five travelers were assigned to `A-ETH-06` on `2027-03-13`.
- **Supporting evidence from the supplied data or rules:** `2027-03-13` is Saturday. `A-ETH-06.days` is `sun`–`fri`, and the activity notes say `"סגורה בשבת"`.
- **Severity:** critical
- **Possible root cause (hypothesis):** The model did not map the ISO date to a weekday, or ignored the activity `days` list.
- **Engineering lesson:** Date-to-weekday conversion and opening-day checks should be done by code, not left to free-form generation.

## Failure 3: Return-day hours and departure timing

- **Scenario and alternative:** `s2` alternatives 1 and 2; `s3` alternatives 1 and 2
- **Failure category:** hard constraint violation
- **What happened:** Every alternative placed a meal on the return day that starts too early, ends too late, or both.
- **Exact evidence from the original model response:**

  `s2` alternative 1:
  > `"date": "2027-03-15"`
  >
  > `"activity_id": "A-ETH-06", "start": "10:00", "end": "11:30"`

  `s2` alternative 2:
  > `"date": "2027-03-15"`
  >
  > `"activity_id": "A-ATH-06", "start": "10:00", "end": "11:30"`

  `s3` alternative 1:
  > `"date": "2027-03-25"`
  >
  > `"activity_id": "A-ETH-06", "start": "12:00", "end": "13:30"`

  `s3` alternative 2:
  > `"date": "2027-03-25"`
  >
  > `"activity_id": "A-ATH-06", "start": "12:00", "end": "13:30"`

- **Expected behavior:** An activity must stay inside opening hours and must finish early enough for the return buffer plus destination transfer.
- **Actual behavior:** The return-day meals conflict with opening hours and/or the latest allowed end time.
- **Supporting evidence from the supplied data or rules:**
  - `A-ETH-06` opens at `12:00`. `A-ATH-06` opens at `12:00`.
  - `T-ETH-R1` departs at `12:30`. With a 180-minute flight buffer and 30-minute Eilat transfer, activities must end by `09:00`.
  - `T-ATH-R1` departs at `10:30`. With a 180-minute flight buffer and 60-minute Athens transfer, activities must end by `06:30`.
- **Severity:** critical
- **Possible root cause (hypothesis):** The model reused a lunch pattern from the format example and did not compute the return-day time window.
- **Engineering lesson:** Arrival and departure windows should be calculated before itinerary generation. A later checker should reject any return-day item that ends after the computed leave time.

## Failure 4: Accessibility violation for Dana

- **Scenario and alternative:** `s2`, alternative 2 (`ATH`)
- **Failure category:** hard constraint violation
- **What happened:** Dana was assigned to an activity with more steps than she can climb.
- **Exact evidence from the original model response:**
  > `"activity_id": "A-ATH-03"`
  >
  > `"traveler_ids": [`
  >
  > `"noa",`
  >
  > `"dana",`
  >
  > `"itai",`
  >
  > `"ran"`
  >
  > `]`
- **Expected behavior:** Dana must not join a hotel or activity whose `steps` value is greater than 10.
- **Actual behavior:** Dana was included in `A-ATH-03` on 11, 12, 13 and 14 March.
- **Supporting evidence from the supplied data or rules:** `dana.max_steps` is `10`. `A-ATH-03.steps` is `14`. The official step rule forbids a place whose `steps` exceed the traveler's `max_steps`.
- **Severity:** critical
- **Possible root cause (hypothesis):** The model checked hotel steps more carefully than activity steps, or treated a free walking tour as unconstrained.
- **Engineering lesson:** Accessibility must be checked for every selected hotel and activity, for every assigned traveler.

## Failure 5: Budget calculation errors

- **Scenario and alternative:** all four alternatives in `s2` and `s3`
- **Failure category:** calculation error
- **What happened:** Reported totals and category sums do not match a package-based recalculation of the itineraries as written.
- **Exact evidence from the original model response:**

  `s2` alternative 1:
  > `"total": 17800`
  >
  > `"transport": 1400`
  >
  > `"activities": 6800`

  `s2` alternative 2:
  > `"total": 18200`
  >
  > `"transport": 2600`
  >
  > `"lodging": 6720`
  >
  > `"local_transport": 400`

  `s3` alternative 1:
  > `"total": 13920`
  >
  > `"transport": 1200`
  >
  > `"lodging": 8720`
  >
  > `"activities": 4000`

  `s3` alternative 2:
  > `"total": 13900`
  >
  > `"transport": 2600`
  >
  > `"activities": 2220`
  >
  > `"local_transport": 400`

- **Expected behavior:** Count outbound and return tickets, lodging by room-night, activities per participant, documents, and local transport for every trip day.
- **Actual behavior:** The reported numbers are internally tidy but factually wrong.
- **Supporting evidence from the supplied data or rules:**

  | Plan | Reported total | Recalculated total | Main mismatch |
  |---|---:|---:|---|
  | `s2` alt 1 | 17800 | 17155 | transport 1400 vs 2800; activities 6800 vs 4755 |
  | `s2` alt 2 | 18200 | 12940 | transport 2600 vs 5200; lodging 6720 vs 4480; local transport 400 vs 500 |
  | `s3` alt 1 | 13920 | 17250 | transport 1200 vs 2000; lodging 8720 vs 9600; activities 4000 vs 5650 |
  | `s3` alt 2 | 13900 | 12900 | transport 2600 vs 5200; activities 2220 vs 2720; local transport 400 vs 500 |

  Recalculation notes:
  - `T-ETH-F1` and `T-ETH-R1` cost 280 per person each way.
  - `T-ETH-B1` costs 120 per person.
  - `T-ATH-F1` and `T-ATH-R1` cost 650 per person each way.
  - `H-ETH-1` costs 900 per double and 600 per single, for 4 nights.
  - `H-ATH-2` costs 560 per double, for 4 nights.
  - Athens local transport is 25 per person per day, for 5 days.
  - The `s2` alternative 1 total of 17155 includes the Saturday `A-ETH-06` assignment as written. That activity is independently invalid because it is closed.

- **Severity:** major
- **Possible root cause (hypothesis):** The model counted only one flight direction and estimated the remaining categories instead of summing the selected IDs.
- **Engineering lesson:** Cost totals should be computed by deterministic code from the chosen IDs. The language model should not be the source of `budget.total`.

## Failure 6: Soft preferences left undocumented

- **Scenario and alternative:** `s2` alternative 2; `s3` alternatives 1 and 2
- **Failure category:** soft preference issue
- **What happened:** Some wishes were not met, and the alternatives did not record those decisions in `tradeoffs`.
- **Exact evidence from the original model response:**

  `s2` alternative 2 uses a non-quiet hotel and no nature activity:
  > `"hotel_id": "H-ATH-2"`

  Its tradeoffs mention only Yael and Ran:
  > `"issue": "יעל לא נוסעת עקב בעיית דרכון"`
  >
  > `"issue": "חריגה מהתקציב האישי של רן"`

  `s3` alternative 1 has no nightlife activity. Its only tradeoff is:
  > `"issue": "הדרכון של יעל פג ב-20 במאי 2027 ולא מתאים ליעדים בחו\"ל"`

  `s3` alternative 2 also has no nightlife activity, and uses:
  > `"hotel_id": "H-ATH-2"`

- **Expected behavior:** Wishes are not hard constraints, but an unmet wish should be recorded in `tradeoffs` with the decision and reason.
- **Actual behavior:** The plans omitted nature, quiet lodging, or nightlife without documenting the tradeoff.
- **Supporting evidence from the supplied data or rules:**
  - Noa asked for `"שקט"` and `"טבע"`.
  - Itai asked for `"חיי לילה"`.
  - `H-ATH-2.quiet` is `false`.
  - `s2` alternative 2 activities are `A-ATH-03` (`culture`), `A-ATH-06` (`food`) and `A-ATH-08` (`nightlife`).
  - `s3` alternative 1 activities are `A-ETH-06`, `A-ETH-04`, `A-ETH-01` and `A-ETH-02`. None has category `nightlife`.
  - `s3` alternative 2 activities are `A-ATH-03`, `A-ATH-06`, `A-ATH-04` and `A-ATH-09`. None has category `nightlife`.
- **Severity:** minor
- **Possible root cause (hypothesis):** The model documented hard-looking conflicts and skipped the softer preference review.
- **Engineering lesson:** After a candidate plan exists, a separate preference pass should compare wishes with the chosen hotel and activities and write any unmet wish into `tradeoffs`.

## Key Findings and Engineering Implications

The single agent produced valid JSON, used real package IDs, often chose accessible hotels and vegetarian meals, and respected arrival-day transfer time. It also noticed that Yael's passport is a real Athens constraint.

It did not reliably support its `infeasible` conclusions, keep a calendar, compute costs, or check every hard constraint in one pass. Alternatives labeled `feasible` still broke hard constraints, and some unmet wishes were left undocumented. This log records unsupported infeasibility conclusions; it does not claim that `s2` or `s3` has a proven feasible solution.

The next design stage should separate proposal from verification. Destination and passport checks, schedule validation, accessibility, cost calculation and preference review need deterministic checks. A later component must be able to reject a plan and force a revision before it is accepted.
