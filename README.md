# TripQuest ✈️

A multi-agent AI travel planner that balances five travelers' constraints, preferences and budgets, with human escalation when no valid plan exists.

Built with Python, LangGraph, Gemini 3.5 Flash-Lite and Pydantic, with a bilingual React and TypeScript interface featuring interactive agent replay.

Four collaborating AI agents combine generative planning with deterministic constraint validation.

**[🎬 Watch Demo Video](https://drive.google.com/file/d/1SqCAgYECS_8rIM13zLquQ_9DbKTwB7CA/view?usp=sharing) | [🌐 Explore Interactive Demo](https://trip-quest-dusky.vercel.app)**

```powershell
cd your_solution\yourProjectCode; .\.venv\Scripts\python.exe -m trip_quest.run_trip --scenario s4   # offline screening, no API key (after the setup in the guide below)
```

**Measured results** (recorded runs, re-checked offline by the validation engine and the official validator):
- `s1`–`s3` feasible, `s4` correctly escalated as infeasible with three alternatives (Eilat, Athens, London), each relaxing one rule. Every plan and alternative passes every hard check, with declared totals equal to the computed ones.
- Every submitted plan keeps the group in one hotel. Every unmet wish and every budget overrun is stated in Hebrew.
- Against the Stage 1 single agent (`s2`, `s3`), blocking violations fell from 4–9 per plan to 0, and both scenarios went from wrongly infeasible to correctly feasible.
- The agents choose destination, transport, lodging and the daily plan. Python checks facts, costs and hard constraints, and rejects a candidate that breaks them.
- After the hard checks, the developer reviewed the earlier submitted plans for pace, cohesion and explanation. That review is recorded separately. The selected release keeps `run13` (`s1`), `run19` (`s2`) and `run18` (`s3`, `s4`).

[🎬 Watch Demo Video](https://drive.google.com/file/d/1SqCAgYECS_8rIM13zLquQ_9DbKTwB7CA/view?usp=sharing) | [🌐 Explore Interactive Demo](https://trip-quest-dusky.vercel.app) · [Setup and execution instructions](your_solution/yourProjectCode/README.md) · [Architecture](your_solution/stage2-team-design/roles.md) · [Engineering decisions](your_solution/yourProjectCode/README.md#engineering--product-decisions) · [Evaluation](your_solution/stage4-travel-agent/EVALUATION.md) · [Human review](your_solution/stage4-travel-agent/HUMAN_EVALUATION.md) · [Recorded results](your_solution/outputs/)

---

All challenge materials in this repository are the property of **Place IL**. They may not be copied or used outside the challenge without prior written permission from Place IL.

כל החומרים בריפו זה הם קניינה של **Place IL**. אסור להעתיק או לעשות בהם שימוש מחוץ לאתגר ללא אישור מראש ובכתב מ-Place IL.

© Place IL
