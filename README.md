# TripQuest ✈️

A multi-agent AI travel planner that balances five travelers' constraints, preferences and budgets, with human escalation when no valid plan exists.

Built with Python, LangGraph, Gemini 3.5 Flash-Lite and Pydantic, with a bilingual React and TypeScript interface featuring interactive agent replay.

Four collaborating AI agents combine generative planning with deterministic constraint validation.

```powershell
cd your_solution\yourProjectCode; .\.venv\Scripts\python.exe -m trip_quest.run_trip --scenario s4   # offline screening, no API key (after the setup in the guide below)
```

**Measured results** (recorded runs, re-checked offline by the validation engine and the official validator):
- `s1`–`s3` feasible, `s4` correctly escalated as infeasible with three alternatives (Eilat, Athens, London), each relaxing one rule. Every plan and alternative passes every hard check, with declared totals equal to the computed ones.
- Every submitted plan keeps the group in one hotel except `s2`. Every unmet wish and every budget overrun is stated in Hebrew.
- Against the Stage 1 single agent (`s2`, `s3`), blocking violations fell from 4–9 per plan to 0, and both scenarios went from wrongly infeasible to correctly feasible.
- 32 recorded live executions: 17 completed, 14 ended on provider or budget limits, 1 ended unresolved. None produced an invalid plan or a false infeasibility claim.

[Setup and execution instructions](your_solution/yourProjectCode/README.md) · [Architecture](your_solution/stage2-team-design/roles.md) · [Engineering decisions](your_solution/yourProjectCode/README.md#engineering--product-decisions) · [Evaluation](your_solution/stage4-travel-agent/EVALUATION.md) · [Recorded results](your_solution/outputs/)

---

All challenge materials in this repository are the property of **Place IL**. They may not be copied or used outside the challenge without prior written permission from Place IL.

כל החומרים בריפו זה הם קניינה של **Place IL**. אסור להעתיק או לעשות בהם שימוש מחוץ לאתגר ללא אישור מראש ובכתב מ-Place IL.

© Place IL
