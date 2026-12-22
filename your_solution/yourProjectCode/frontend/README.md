# TripQuest frontend

A read-only React + TypeScript + Vite app that presents the recorded results of the Trip Quest multi-agent system.

It never calls a model and holds no secrets. Everything it shows is read from the project's own files:

| Shown in the UI | Read from |
| --- | --- |
| Scenarios, travelers, constraints | `instructions_and_data/scenarios/s*.json` |
| Trip plans, alternatives, trade-offs | `your_solution/outputs/trip_plan_s*.json` |
| Official traces | `your_solution/outputs/trace_s*.json` |
| Agent Replay (steps, engine checks, reasons) | `your_solution/stage4-travel-agent/evidence/run*/s*/run_log.json` and `decisions.json` |
| Flights, hotels, activities, prices | `instructions_and_data/data/*.json` |

Nothing is copied: Vite reads those files directly (`src/data/raw.ts`, via `import.meta.glob`). A typed adapter (`src/data/adapter.ts`) validates their shape and finds which recorded run produced each submitted output by comparing the JSON content of the saved copies with the submitted files. A replay is only offered when such a run exists.

## Run it

```powershell
cd your_solution/yourProjectCode/frontend
npm install
npm run dev        # http://127.0.0.1:5173
```

Other scripts: `npm run typecheck`, `npm test`, `npm run build`, `npm run preview`.

## Structure

- `src/data/` typed adapter, replay builder, `explain.ts` (plain-language explanation of each replay step), passport and traveler-profile logic, per-traveler cost analysis, vocabulary, tests
- `src/i18n/` English and Hebrew message dictionaries (`messages.en.ts`, `messages.he.ts`), translated names and scenario texts (`content.ts`), a generated English version of the recorded Hebrew texts (`recorded.en.ts`)
- `src/components/` header, hero (arch picture + compact recorded replay), traveler strip, scenario panels, behind-the-scenes diagram, replay graph/timeline, plan and alternatives views, `HebrewText`
- `src/pages/` home, scenario result, full replay
- `src/styles/` design-kit tokens and components (`theme.css` merged into `base.css`: paper, ink, royal blue, aqua, lilac; Bodoni Moda + DM Sans, Heebo for Hebrew), layout and page styles

## Notes and limits

- Traveler portraits (`public/avatars/<id>.webp`) and destination pictures (`public/destinations/{eilat,athens,london}.webp`) come from the design kit. They are generated illustrations of fictional travelers and places, not photographs; the About section says so. A missing portrait falls back to a monogram.
- The hero preview follows the replay: while it plays, the picture matches the destination of the current step; for an infeasible plan it is labelled as an alternative that was not approved. There is no independent rotation.
- Fonts are bundled locally with Fontsource (`@fontsource/bodoni-moda`, `@fontsource/dm-sans`, `@fontsource-variable/heebo`).
- The day-by-day view (`Itinerary`, built by `src/data/itinerary.ts`) shows one day at a time with an optional all-days mode. Day totals are computed from the plan and `activities.json` and add up to the verified activity budget (covered by a test).
- The replay is paced for reading (about 2.8 s per step); the recorded run lasted longer and is labelled as such.
- Language: English by default, with an EN / HE switch (saved in `localStorage`, sets `<html lang dir>`). All interface text, scenario descriptions, traveler notes, results and replay explanations are localized from the local dictionaries; no translation service is called and the official JSON files are not changed. Recorded Hebrew texts from the outputs have a local English translation (`recorded.en.ts`, keyed by the exact original text); anything without one is shown in its original Hebrew. In Hebrew mode the original catalog names are used.
- Replay explanations are built deterministically from the recorded steps (IDs, violation codes, evidence and decision fields). A reason is only shown when the recording states it. Every step keeps a "Technical details" section with the original recorded message, the Gemini rationale and the engine checks.
- Layout uses logical CSS properties so RTL works without a second stylesheet; directional icons use the `.flip` class. The agent graph and scrubber stay left-to-right in both languages.
- Passport rules: `src/data/passport.ts` derives the required validity date from the travel rules and the scenario dates. A destination that needs a newer passport only becomes possible once the traveler actually meets that requirement before travelling.
