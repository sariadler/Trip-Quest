# Trip Quest project code

This folder contains the implementation for The Trip Quest.

## Template requirements

Keep this folder free of a real `.env`, `node_modules`, and `venv`.
Required: this `README.md` with a short "How to run" section, and `.env.example` with key names and no values.

## Environment setup (Windows PowerShell)

Use Python 3.13. The Windows Store aliases `python` and `python3` may not point to a real interpreter. Prefer `py -3.13`, or call the virtual-environment interpreter directly.

From the repository root:

```powershell
py -3.13 -m venv your_solution\yourProjectCode\.venv
your_solution\yourProjectCode\.venv\Scripts\python.exe -m pip install --upgrade pip
your_solution\yourProjectCode\.venv\Scripts\python.exe -m pip install -r your_solution\yourProjectCode\requirements.txt
Copy-Item your_solution\yourProjectCode\.env.example your_solution\yourProjectCode\.env
```

Then edit `your_solution/yourProjectCode/.env` locally and set `GEMINI_API_KEY` and `GEMINI_MODEL`. Do not commit `.env`.

If PowerShell activation is restricted, skip `Activate.ps1` and keep using:

```powershell
your_solution\yourProjectCode\.venv\Scripts\python.exe
```

## How to run

Stage 1 uses one Gemini agent and one generation request per scenario.

Assemble the prompt without calling Gemini:

```powershell
your_solution\yourProjectCode\.venv\Scripts\python.exe your_solution\yourProjectCode\stage1_baseline.py --scenario s2 --assemble-only
your_solution\yourProjectCode\.venv\Scripts\python.exe your_solution\yourProjectCode\stage1_baseline.py --scenario s3 --assemble-only
```

Run the Stage 1 baseline for the required scenarios:

```powershell
your_solution\yourProjectCode\.venv\Scripts\python.exe your_solution\yourProjectCode\stage1_baseline.py --scenario s2
your_solution\yourProjectCode\.venv\Scripts\python.exe your_solution\yourProjectCode\stage1_baseline.py --scenario s3
```

Original responses are saved under `your_solution/stage1-single-agent/baseline_evidence/<scenario_id>/`. They are not written to `your_solution/outputs/`.

Local tests that do not call Gemini:

```powershell
your_solution\yourProjectCode\.venv\Scripts\python.exe -m pytest your_solution\yourProjectCode\tests
```

Official output validation, from the repository root:

```powershell
py -3.13 instructions_and_data\selfValidationTool\validate.py
```
