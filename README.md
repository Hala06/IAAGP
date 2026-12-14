# IAAGP — Identity and Access Audit & Governance Platform

A portfolio project for reviewing **synthetic** employee and access records,
flagging discrepancies against a fictional access policy, and tracking reviewer
decisions. It has a command line and a local web API. Relates to IAM and GRC.

All data is fictional. Findings are recommendations that need a person to review
them. IAAGP records decisions about grants; **it never changes anyone's access.**

## Local setup

The command line needs only Python 3.11 or later. The API and its tests need
the packages in `requirements-dev.txt`:

```
python -m venv .venv
.venv\Scripts\activate            # Windows; on macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest                  # without FastAPI installed, the API tests are skipped
python -m iaagp_api               # API on http://127.0.0.1:8000, docs at /docs
```

## Current rules

| Finding | Code | Trigger |
|---|---|---|
| Unknown owner | `unknown_owner` | Grant's `id` isn't in the staff file |
| Owner not confirmed active | `owner_not_active` | Staff `status` is not `active` |
| Admin outside approved IT role | `admin_outside_it` | `access=admin` and owner `role` isn't `IT` |
| Expired grant | `expired_grant` | `expires` date is before the review date |

The **code** is a stable identifier for programs (defined in `review.REASONS`).
The CLI, the JSON report and the database keep using the descriptions, so their
output and stored data are unchanged. The API returns both.

## Run

```
python review.py                                  # built-in demo + self-check
python review.py data/staff.csv data/grants.csv   # review CSV files
python -m pytest                                  # tests
```

CSV headers: staff `id,status,role`; grants `id,access,expires` (ISO date or blank).

**The CSV command reviews as of today's date** (`date.today()`), so the same
files can give different findings on different days. For example, the grant in
`data/examples/messy_grants.csv` that expires `2026-12-10` has no expiry finding
on 2026-12-10 and is reported as "Expired grant" from 2026-12-11. A grant is valid
through its expiry date. The built-in demo and the tests use a fixed review date.

## Input validation

Invalid input exits with status 2. Every problem goes to stderr and nothing is
written to stdout, so a partial report can't be mistaken for a complete one.

| Input | Result |
|---|---|
| Missing required column | Input error, naming the file and the column |
| Record with fewer columns than the header (a required field is **missing**) | Input error, naming the file, record and each missing field |
| Blank `id` (staff or grant) | Input error |
| Duplicate staff `id` after trimming | Input error |
| `expires` not `YYYY-MM-DD` or not a real date | Input error, naming the file, record, field and expected format |
| Blank `expires`, written as an empty value (`E001,admin,`) | Allowed (no expiry) |
| Grant `id` not found in staff | Valid. Reported as an **Unknown owner** finding |

Normalisation is used only for comparisons:

- Surrounding whitespace is trimmed from every field.
- `status`, `role` and `access` are compared case-insensitively.
- IDs stay **case-sensitive**: `E001` and `e001` are different people.
- The report shows the **original** values, spaces and case included, as evidence.

**Missing and empty are different.** `E001,admin,` has an empty `expires`, which
is allowed. `E001,admin` has no `expires` field at all: the record is
structurally incomplete, so it is rejected. A trailing comma fixes it. The same
rule applies to staff records, to `review.py`, to `reviewer.py import` and to
API imports. Databases imported before this check still display such rows,
with the missing fields shown as `null` in the evidence.

**Positions are CSV record numbers, not physical line numbers.** The header is
record 1. Blank lines are skipped, and a quoted field that spans several lines
is still one record. So in a file with blank or multiline rows, "record 4" may
sit on a later line in a text editor. The JSON report's `row` key uses the same
numbering. The name `row` is kept for compatibility.

Try `data/examples/messy_*.csv` (valid but messy) and `data/examples/bad_*.csv`
(invalid).

## Reviewer workflow (SQLite)

`reviewer.py` saves a review as a **run** in a local SQLite file (`iaagp.db` by
default, ignored by Git) so reviewers can record decisions against findings.
`review.py` and its JSON output are unchanged.

```
python reviewer.py import data/staff.csv data/grants.csv --as-of 2026-12-10
python reviewer.py list                # find the row for account E002 and note its ID
python reviewer.py show <ID>           # check the evidence is the account you mean
python reviewer.py decide <ID> --account E002 --decision "Escalate" \
    --reviewer "Your name" \
    --rationale "Grant E002 is admin; staff record shows role Marketing, outside the approved IT role."
```

Finding IDs depend on what is already in the database, so always look them up
with `list` and `show` rather than reusing a number from an example.

**`--db PATH` goes before the subcommand**, for example
`python reviewer.py --db demo.db list`. Only `import` creates a database. `list`,
`show` and `decide` refuse a path that doesn't exist (exit 1) and create no file,
so a mistyped path can't look like an empty review. A path to a file that
isn't an IAAGP database (for example a CSV file, or another program's SQLite
file) is reported in one `Error:` line with exit 1, and the file isn't changed.

- **Import** reads and validates both CSV files before opening the database. A
  run stores its review date, source file names, each finding and the original
  grant and owner rows. Invalid input exits 2 and an unreadable or missing file
  exits 1. In both cases nothing is saved, no new database is created and an
  existing one is left unchanged. Grants with no findings are counted but not
  stored.
- **Decisions** must be `Recommend revocation`, `Accept exception` or `Escalate`,
  with a reviewer name and a non-blank rationale. The timestamp is generated by
  the application in UTC and can't be supplied by the user.
- **`--account` must match the finding's grant ID**, compared after trimming and
  case-sensitively. A mismatch is refused (exit 1) and nothing is recorded. The
  grant ID is used, not the owner, so the check also works for unknown owners.
  This catches typing the wrong finding number.
- **Reviewer names are self-reported.** There is no login, so a name is a label,
  not proof of identity.
- **History is append-only.** A new decision adds an entry and never replaces an
  earlier one. `show` lists them oldest first.
- **Imported runs and findings are read-only.** The application only inserts
  them. SQLite triggers refuse `UPDATE` and `DELETE` on `runs`, `findings` and
  `decisions`, so an accidental SQL edit can't quietly change evidence or history.
  This guards against mistakes. It is **not** tamper-proofing: anyone who can
  write the database file can drop the triggers, edit rows or replace the file.
- **When older databases are upgraded.** `list` and `show` open the database
  read-only (SQLite `mode=ro`). They never install triggers or change the file,
  so they also work on a read-only file. Databases made before the run and
  finding triggers existed get all of them at the next successful `import` or
  `decide`, in the same transaction as that write. Existing rows, IDs and
  decision order are kept. If the write is rejected (invalid decision, wrong
  account) or fails, the upgrade is rolled back with it, so a database never has
  only some of the triggers.
- **Read-only databases.** `import` and `decide` against a read-only file stop
  with `Error: cannot write to ...: the database is read-only. Nothing saved.`
  (exit 1).
- `--as-of` defaults to today's **local** date, while decision timestamps are UTC,
  so the two can show different calendar dates.

## Web API (FastAPI, local only)

`iaagp_api` is a local REST API over the same review engine and database code
as the command line. It is the backend for a future web interface.

```
python -m iaagp_api                        # http://127.0.0.1:8000
python -m iaagp_api --port 8001 --reload   # another port, restart on code changes
```

Interactive documentation is at `http://127.0.0.1:8000/docs` (the OpenAPI schema
is at `/openapi.json`). The server binds to `127.0.0.1` only, so it isn't
reachable from other machines.

**Frontend developers: see [`docs/API.md`](docs/API.md)** for the response
models, filters, pagination, decision options, error codes and how to generate
TypeScript types from the committed [`docs/openapi.json`](docs/openapi.json).
After changing the API, run `python -m iaagp_api.openapi` to refresh that file;
a test fails if it is out of date.

### Database

The API uses its own demonstration database, **`iaagp-demo.db`** in the
repository folder (ignored by Git). Set `IAAGP_DB` to use another file:

```
set IAAGP_DB=C:\path\to\other-demo.db        (Windows cmd)
$env:IAAGP_DB = "C:\path\to\other-demo.db"   (PowerShell)
export IAAGP_DB=/path/to/other-demo.db       (macOS/Linux)
```

It refuses to start against the command line's `iaagp.db`, so demo imports and
decisions can't change that file. As with the command line:

- **Reads never write.** They use a read-only SQLite connection. A missing or
  empty database file reads as an empty database and no file is created. Reads
  don't upgrade an older database.
- **Only an import creates the database.** Recording a decision against a
  missing database returns 404 and creates nothing.
- **Imports are transactional.** Both files are read and validated before the
  database is opened. Invalid input saves nothing and creates no database.
- **Decision history is append-only** and imported evidence is read-only, with
  the same SQLite triggers. Any import or decision installs them, in the same
  transaction, on databases made before they existed.

### Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Status, database file name and whether it exists |
| GET | `/api/meta` | Allowed decisions, finding statuses, reason codes and descriptions, page size limit, reviewer-identity and data notices |
| GET | `/api/summary` | Dashboard totals: runs, grants reviewed, findings, decided/undecided, decisions recorded, findings by reason and by latest decision, latest run |
| GET | `/api/runs` | Review runs, newest first, with finding counts |
| GET | `/api/runs/{run_id}` | One run with counts by reason and by latest decision |
| POST | `/api/runs` | Import uploaded CSVs as a new run (multipart: `staff_file`, `grants_file`, optional `as_of`) |
| GET | `/api/datasets` | Built-in fictional datasets: `sample`, `messy`, `invalid` |
| POST | `/api/datasets/{name}/import` | Import a built-in dataset (JSON body, optional `{"as_of": "YYYY-MM-DD"}`) |
| GET | `/api/findings` | Findings in ID order. Filters: `run_id`, `status` (`undecided` or `decided`), `decision` (latest decision), `reason` (reason code). Paging: `limit` (1-500, default 100), `offset` |
| GET | `/api/findings/{finding_id}` | Finding with its original evidence and decision history |
| GET | `/api/findings/{finding_id}/decisions` | Decision history, oldest first |
| POST | `/api/findings/{finding_id}/decisions` | Append a decision (JSON: `account`, `decision`, `reviewer`, `rationale`) |

There are no update or delete endpoints, and none that change access.

Notes on the data returned:

- **`as_of` works like `--as-of`.** It must be strict `YYYY-MM-DD` and defaults
  to today's local date.
- **Uploaded files are labelled `upload:<file name>`** in the run, for example
  `upload:staff.csv`. Datasets keep their repository path, such as
  `data/staff.csv`, as the command line stores them.
- **Findings carry `reason_codes`** beside the `reasons` descriptions, in the
  same order. The dashboard and run detail include `findings_by_reason_code`,
  with all four codes always present.
- **Finding counts by reason can add up to more than the number of findings**,
  because one grant can break several rules.
- **`decision` filters and dashboard counts use each finding's latest decision.**
- **Decisions use the same checks as `decide`.**
  - `account` must match the finding's grant ID (trimmed, case-sensitive).
  - The decision must be one of the three allowed values (case-insensitive).
  - The reviewer and rationale can't be blank.
  - The server sets the UTC timestamp. A client can't send one.
- **Reviewer names are self-reported.** Every decision is returned as
  `reviewer_self_reported` with `"reviewer_verified": false`. The response to a
  new decision includes a notice that no access was changed.
- **Uploads are limited to 1,000,000 bytes per file** and must be UTF-8 (a BOM is
  allowed).

Example:

```
curl -X POST http://127.0.0.1:8000/api/datasets/sample/import -H "Content-Type: application/json" -d "{\"as_of\": \"2026-12-10\"}"
curl "http://127.0.0.1:8000/api/findings?status=undecided"
curl -X POST http://127.0.0.1:8000/api/findings/1/decisions -H "Content-Type: application/json" -d "{\"account\": \"E002\", \"decision\": \"Escalate\", \"reviewer\": \"Reviewer (demo)\", \"rationale\": \"Grant E002 is admin; staff record shows role Marketing, outside the approved IT role.\"}"
```

### Errors

Every error has the same shape. `problems` lists each input problem, or is empty:

```json
{"error": {"code": "invalid_input", "message": "Input error - nothing saved.",
           "problems": ["upload:grants.csv record 3, field 'id': grant owner ID is blank"]}}
```

| Status | Codes | When |
|---|---|---|
| 404 | `run_not_found`, `finding_not_found`, `dataset_not_found`, `not_found` | Unknown ID, dataset or path |
| 409 | `account_mismatch` | `account` isn't the finding's grant ID. Nothing recorded |
| 413 | `file_too_large` | An upload is over the size limit. Nothing saved |
| 422 | `invalid_input` | CSV content fails validation (same messages as the command line) |
| 422 | `invalid_csv`, `invalid_encoding` | File can't be parsed as CSV, or isn't UTF-8 |
| 422 | `invalid_as_of` | `as_of` isn't a real `YYYY-MM-DD` date |
| 422 | `invalid_decision` | Decision value, account, reviewer or rationale rejected by `record_decision` |
| 422 | `invalid_request` | Missing, unexpected or wrongly typed fields and parameters |
| 500 | `database_error` | The database file can't be used, for example it isn't SQLite |
| 500 | `internal_error` | Unexpected failure. Details stay in the server log |
| 503 | `database_read_only` | The database file is read-only. Nothing saved |

## Architecture

```
review.py            policy rules and CSV validation (unchanged rules, JSON output)
reviewer.py          SQLite storage, transactions, triggers, decision checks + CLI
iaagp_api/queries.py read-only counts and filters for runs, findings and the dashboard
iaagp_api/schemas.py request and response models (shown in /docs)
iaagp_api/main.py    FastAPI routes, error mapping, database configuration
iaagp_api/openapi.py exports docs/openapi.json for the frontend
```

- **The API adds no policy of its own.** Imports call `review.review()` and
  `reviewer.save_run()`. Decisions call `reviewer.record_decision()`. Finding
  details come from `reviewer.get_finding()`.
- **`iaagp_api/queries.py` only counts and filters** rows that are already stored.
- **`review.read_rows()`** reads CSV from any text stream. `load()` now uses it,
  so uploads and files are validated by the same code. The command line and the
  JSON report are unchanged.
- **Each request opens its own SQLite connection.** Reads are read-only. Writes
  use the existing `BEGIN IMMEDIATE` transactions.

## Limitations

- **Local development only.** There is no authentication, authorisation, HTTPS
  or CORS configuration, and no rate limiting. Reviewer names are self-reported
  labels.
- **No integration with identity providers or real systems.** Data comes from
  fictional CSV files.
- **Timestamps have one-second resolution.** Decision order comes from the
  insertion sequence.
- **SQLite suits one local user.** Concurrent writers wait on SQLite's lock and
  are not load-tested.
- **Records with more columns than the header are still accepted.** The extra
  values are kept in the stored evidence under a `null` key. Only records with
  missing fields are rejected.
- **`import` into an existing SQLite file from another program** adds IAAGP's
  tables to it, as before. Only `list` and `show` refuse such files.
- **No severity levels.** Reason codes identify findings but don't rank them.
