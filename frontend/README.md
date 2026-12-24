# IAAGP frontend

The Identity and Access Audit & Governance Platform records recommendations and leaves permissions in every source system untouched. Use synthetic data only.

## Standalone portfolio demo

From this directory, run `npm ci`, `npm run build:demo` and `npm run preview:demo`. Serve only `dist-demo/` on a static host with a fallback to `index.html` for application routes. The demo uses the bundled synthetic inputs and the four findings from the sample reviewed on 2026-12-10. It runs entirely in the browser with no API or proxy. **Synthetic inputs** shows both source CSVs. Uploading files requires the local version.

The demo stores fictional reviewer names, recommendations and rationales in the current tab’s `sessionStorage` under `iaagp.synthetic.v1`. They survive refresh. **Reset demo** clears that tab’s decisions and returns to Overview. Closing the tab normally ends the session. Use fictional names and notes.

Run `node scripts/verify-demo.mjs http://127.0.0.1:4173` against the standalone preview to exercise the desktop and mobile journeys in Chrome. To regenerate the fixture, run `.\.venv\Scripts\python.exe -m frontend.scripts.export_demo` from the repository root. It imports only the built-in sample into a fresh temporary SQLite database.

## Local API-backed workflow

The local version uses FastAPI and SQLite for imports, evidence and append-only decision history. Reviewer names are self-reported. The API binds to loopback and has no authentication or authorization. Public write endpoints would require authenticated reviewers, enforced permissions, protected persistent storage with backups, HTTPS, and request limits. The portfolio deployment contains only static assets.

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
npm.cmd ci
npm.cmd run dev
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

The contract generator reads the committed backend schema with `openapi-typescript@7.13.0`. To check the API-backed build locally, keep FastAPI running and run `npm run preview`. Use `npm run build:demo` for public hosting.

The Playwright test uses installed Chrome and launches its own FastAPI and Vite processes on ports 18401 and 18519 with a fresh synthetic database under `.demo/`. It can run while the demonstration servers are open. Set `IAAGP_TEST_PYTHON` if the repository's Python environment is elsewhere. Set `IAAGP_RECORD=1` to also generate a WebM walkthrough. Browser evidence is written under `test-results/`. Playwright's video support requires its FFmpeg helper.

The existing Python suite can be run from the repository root with `.\.venv\Scripts\python.exe -m pytest -q`.

## Scope

Decision history belongs to an individual finding. Reviewer labels are self-reported and unverified. Imported evidence and recorded decisions are read-only. Each successful import creates a new run, including repeat imports of the same dataset.
