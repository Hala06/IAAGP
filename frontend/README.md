# IAAGP frontend

Local interface for the Identity and Access Audit & Governance Platform. Use only synthetic data.

## Start locally

From the repository root in PowerShell:

```powershell
New-Item -ItemType Directory -Force frontend/.demo | Out-Null
$env:IAAGP_DB = Join-Path (Get-Location) ("frontend/.demo/local-" + [guid]::NewGuid() + ".db")
.\.venv\Scripts\python.exe -m iaagp_api
```

If the Python environment is missing, create it and install the repository's `requirements-dev.txt` first. The API listens on `127.0.0.1:8000`. Each fresh database path begins with an empty workspace. Reuse that path if you want to keep a particular synthetic session.

In a second terminal:

```powershell
cd frontend
npm ci
npm run dev
```

Open <http://127.0.0.1:5193/>. Vite proxies relative `/api` traffic to the loopback API. If the frontend port is occupied, pass a free port with `npm run dev -- --port 5195`.

In Import Centre, import **Sample** and **Messy** with review date **2026-12-10** for reproducible results. Sample reviews five grants and produces four findings. Messy reviews three grants and produces two findings. The **Invalid** dataset demonstrates validation errors without creating a run.

## Verify and build

```powershell
npm run api:types
npm run typecheck
npm run lint
npm run build
npm test
```

The contract generator reads the committed backend schema with `openapi-typescript@7.13.0`. To check the production build locally, keep FastAPI running and run `npm run preview`.

The Playwright test uses installed Chrome and launches its own FastAPI and Vite processes on ports 18401 and 18519 with a fresh synthetic database under `.demo/`. It can run while the demonstration servers are open. Set `IAAGP_TEST_PYTHON` if the repository's Python environment is elsewhere. Set `IAAGP_RECORD=1` to also generate a WebM walkthrough. Browser evidence is written under `test-results/`. Playwright's video support requires its FFmpeg helper.

The existing Python suite can be run from the repository root with `.\.venv\Scripts\python.exe -m pytest -q`.

## Scope

Decision history belongs to an individual finding. Reviewer labels are self-reported and unverified. Imported evidence and recorded decisions are read-only. Each successful import creates a new run, including repeat imports of the same dataset.
