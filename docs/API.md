# IAAGP API: guide for frontend developers

IAAGP is the Identity and Access Audit & Governance Platform. This guide covers
its local REST API (`iaagp_api`). The machine-readable contract is
[`openapi.json`](openapi.json) in this folder. The running server also serves it
at `/openapi.json`, with interactive documentation at `/docs`.

All data is fictional.

- **Findings are recommendations for human review.**
- **Decisions are recorded, never acted on.** The API has no endpoint that
  changes access, and none that updates or deletes stored data.
- **Reviewer names are self-reported labels**, not verified identities.

## 1. Running the API for frontend work

```
.venv\Scripts\activate               # macOS/Linux: source .venv/bin/activate
python -m iaagp_api                  # http://127.0.0.1:8000
```

The server only listens on `127.0.0.1`. It has no CORS configuration, so in
development a React app should send `/api` requests through its dev server's
proxy rather than call port 8000 directly. With Vite:

```ts
// vite.config.ts
export default defineConfig({
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
});
```

The API uses its own demo database (`iaagp-demo.db`, or the path in
`IAAGP_DB`). To load data, call `POST /api/datasets/sample/import`.

## 2. Generating TypeScript types

The types are generated from the **committed** `docs/openapi.json`, so the
frontend can be built without a running server. The tool version is pinned so
everyone generates the same output.

1. **Refresh the schema** after any API change, and commit the result:

   ```
   python -m iaagp_api.openapi            # writes docs/openapi.json
   python -m iaagp_api.openapi --check    # exit 1 if the file is out of date
   ```

   `tests/test_api.py::test_committed_openapi_schema_is_current` fails if the
   file and the code disagree. Building the schema never opens a database.

2. **Generate the types** from the frontend project. This needs Node.js 18 or
   later; it was verified with Node 22.14 and npm 10.9:

   ```
   npx --yes openapi-typescript@7.13.0 ../docs/openapi.json -o src/api/schema.d.ts
   ```

   In the frontend's `package.json`, pin it as a dev dependency with a script:

   ```json
   "devDependencies": { "openapi-typescript": "7.13.0" },
   "scripts": { "api:types": "openapi-typescript ../docs/openapi.json -o src/api/schema.d.ts" }
   ```

3. **Use the generated types:**

   ```ts
   import type { components, operations } from "./api/schema";

   type Finding       = components["schemas"]["Finding"];
   type FindingDetail = components["schemas"]["FindingDetail"];
   type ApiError      = components["schemas"]["ErrorResponse"];
   type ReasonCode    = components["schemas"]["Reason"]["code"];   // "unknown_owner" | ...
   type FindingsQuery = NonNullable<operations["list_findings"]["parameters"]["query"]>;
   ```

   Each `operationId` is the name of the function that handles the route, such
   as `list_findings` or `decide`, so names stay stable for typed clients like
   `openapi-fetch`. This was checked by generating `schema.d.ts` and
   type-checking example code with `tsc --strict` (TypeScript 5.6.3). An unknown
   reason code is a compile-time error.

## 3. Endpoints

| Method | Path | Operation | Success | Error statuses |
|---|---|---|---|---|
| GET | `/api/health` | `health` | 200 `Health` | 500 |
| GET | `/api/meta` | `meta` | 200 `Meta` | 500 |
| GET | `/api/summary` | `summary` | 200 `Summary` | 500 |
| GET | `/api/runs` | `list_runs` | 200 `Run[]` (newest first) | 500 |
| POST | `/api/runs` | `import_upload` | 201 `ImportResult` | 413, 422, 500, 503 |
| GET | `/api/runs/{run_id}` | `get_run` | 200 `RunDetail` | 404, 422, 500 |
| GET | `/api/datasets` | `list_datasets` | 200 `Dataset[]` | 500 |
| POST | `/api/datasets/{name}/import` | `import_dataset` | 201 `ImportResult` | 404, 422, 500, 503 |
| GET | `/api/findings` | `list_findings` | 200 `FindingPage` | 422, 500 |
| GET | `/api/findings/{finding_id}` | `show_finding` | 200 `FindingDetail` | 404, 422, 500 |
| GET | `/api/findings/{finding_id}/decisions` | `decision_history` | 200 `DecisionHistory` | 404, 422, 500 |
| POST | `/api/findings/{finding_id}/decisions` | `decide` | 201 `DecisionRecorded` | 404, 409, 422, 500, 503 |

## 4. Response models

Every field of every response model is listed below; the table is checked
against the schema by `tests/test_api.py::test_docs_list_every_response_field`.

| Model | Fields (all always present) | Notes |
|---|---|---|
| `Health` | `status`, `database`, `database_exists` | `database` is the file name only |
| `Meta` | `name`, `version`, `decisions`, `finding_statuses`, `finding_reasons`, `max_page_size`, `reviewer_identity`, `notice` | `finding_reasons` is `{code, description}[]` |
| `Summary` | `runs`, `grants_reviewed`, `findings`, `undecided`, `decided`, `decisions_recorded`, `findings_by_reason`, `findings_by_reason_code`, `findings_by_latest_decision`, `latest_run` | `findings_by_reason_code` is `ReasonCounts`; `findings_by_reason` is keyed by description; `latest_run` is a `Run` or `null` |
| `Run` | `id`, `review_date`, `staff_file`, `grants_file`, `grants_reviewed`, `imported_at_utc`, `findings`, `undecided`, `decided` | |
| `RunDetail` | `id`, `review_date`, `staff_file`, `grants_file`, `grants_reviewed`, `imported_at_utc`, `findings`, `undecided`, `decided`, `findings_by_reason`, `findings_by_reason_code`, `findings_by_latest_decision` | `Run` plus the three breakdowns |
| `Dataset` | `name`, `description`, `staff_file`, `grants_file` | |
| `ImportResult` | `run`, `message` | `run` is a `RunDetail` |
| `FindingPage` | `total`, `limit`, `offset`, `items` | `items` is `Finding[]` |
| `Finding` (list item) | `id`, `run_id`, `record`, `account`, `access`, `reasons`, `reason_codes`, `latest_decision`, `decision_count` | |
| `FindingDetail` | `id`, `run_id`, `record`, `account`, `access`, `review_date`, `staff_file`, `grants_file`, `imported_at_utc`, `reasons`, `reason_codes`, `evidence`, `latest_decision`, `decisions` | **Has no `decision_count`**: use `decisions.length`. `evidence` is `{grant, owner}` |
| `DecisionHistory` | `finding_id`, `account`, `decisions` | |
| `Decision` | `sequence`, `decision`, `reviewer_self_reported`, `reviewer_verified`, `rationale`, `decided_at_utc` | `reviewer_verified` is always `false` |
| `DecisionRecorded` | `finding_id`, `account`, `decision`, `history_length`, `notice` | `decision` is the new `Decision`; `history_length` counts the whole history |

How to read the fields:

- **Dates and times are text.**
  - `review_date` is a `YYYY-MM-DD` string.
  - `imported_at_utc` and `decided_at_utc` are UTC strings in the form
    `YYYY-MM-DDTHH:MM:SSZ`, to the second.
- **`account` and `access` are display values.**
  - They are trimmed.
  - They are `""` when an older import stored the field as missing.
- **`evidence.grant` and `evidence.owner` are the original rows**, exactly as
  imported: untrimmed and in their original case.
  - Show them as evidence, not as normalised data.
  - `owner` is `null` for an unknown owner.
  - Values can be `null` in databases imported before Phase 2.5.
- **`record` is the CSV record number** in the grants file. The header is
  record 1.
- **`latest_decision` is the most recent decision**, or `null` if there is none.
- **`decisions` are listed oldest first.**

## 5. Finding reasons

| Code | Description |
|---|---|
| `unknown_owner` | Unknown owner |
| `owner_not_active` | Owner not confirmed active |
| `admin_outside_it` | Admin outside approved IT role |
| `expired_grant` | Expired grant |

- **Use `reason_codes` in program logic**: filters, icons, colours and
  translations.
- **Use `reasons` as display text.** The two lists are in the same order. One
  finding can have several reasons.
- **A `null` entry in `reason_codes`** means a stored description that this
  version doesn't recognise. Fall back to the description.
- **The codes are derived when the data is read**, so older databases need no
  migration. The CLI and the JSON report still show only the descriptions.
- **There are no severity levels yet.**

## 6. Filters and pagination

`GET /api/findings` accepts these query parameters, which can be combined:

| Parameter | Values | Meaning |
|---|---|---|
| `run_id` | integer | Findings from that run |
| `status` | `undecided` or `decided` | Whether the finding has any decision |
| `decision` | `Recommend revocation`, `Accept exception`, `Escalate` (exact) | The **latest** decision is this value |
| `reason` | a reason code | The finding includes this reason |
| `limit` | 1 to 500, default 100 | Page size (`Meta.max_page_size`) |
| `offset` | 0 or more, default 0 | Number of findings to skip |

- **Results are in ascending finding ID order.**
- **`total` counts every match**, ignoring `limit` and `offset`. Use it to work
  out the number of pages.
- **A value outside the allowed set returns 422 `invalid_request`.** An unknown
  `run_id` simply matches nothing.

## 7. Recording decisions

`POST /api/findings/{finding_id}/decisions` with this JSON body:

```json
{"account": "E002", "decision": "Escalate", "reviewer": "Reviewer (demo)",
 "rationale": "Grant E002 is admin; staff record shows role Marketing, outside the approved IT role."}
```

| Field | Rule |
|---|---|
| `account` | Must equal the finding's grant account ID. It is trimmed and case-sensitive. A different account returns 409 `account_mismatch` and nothing is recorded. There is no separate length limit, so any ID that could be imported can be confirmed, and IDs are never truncated or changed |
| `decision` | One of `Meta.decisions`, compared case-insensitively and stored in the canonical form |
| `reviewer` | Not blank, up to 100 characters. **Self-reported**: label it that way in the UI |
| `rationale` | Not blank, up to 2000 characters |

The request is refused with 422 `invalid_request` if it includes any other
field. A client can't send a timestamp, because the server generates it in UTC.

**Suggested UI:**

- **Pre-fill `account`** from the finding, but show it as a visible
  confirmation.
- **After saving**, show the `notice` from the response. It says that no access
  was changed.

## 8. Imports

- **Built-in dataset:** `POST /api/datasets/{name}/import` with an optional JSON
  body `{"as_of": "YYYY-MM-DD"}`. The datasets are `sample`, `messy` and
  `invalid`; `GET /api/datasets` lists them.
- **Upload:** `POST /api/runs` as `multipart/form-data` with the fields
  `staff_file`, `grants_file` and optionally `as_of`.
  - Each file must be UTF-8 and at most 1,000,000 bytes.
  - The run stores the file names as `upload:<name>`.
- **`as_of`** must be a strict `YYYY-MM-DD` date. It defaults to today's local
  date on the server.
- **Validation:**
  - Required headers: staff `id,status,role`; grants `id,access,expires`.
  - Every record must have a value for every required column. An empty value
    is a value: `E001,admin,` is valid, with no expiry. `E001,admin` is
    rejected because the record is missing a field.
- **All or nothing.** Every problem is reported in `problems` in one response,
  and an invalid import saves nothing.

## 9. Errors

Every error, including 404 for an unknown path and unexpected 500s, has the same
shape:

```json
{"error": {"code": "invalid_input", "message": "Input error - nothing saved.",
           "problems": ["upload:grants.csv record 3, field 'expires': missing, the record has fewer columns than the header (give an empty value, e.g. a trailing comma, if there is none)"]}}
```

`code` is a stable enum (`ErrorDetail.code` in the schema) for program logic.
`message` and `problems` are written for people: show them as they are.

| Status | Code | Meaning |
|---|---|---|
| 404 | `run_not_found`, `finding_not_found`, `dataset_not_found` | Unknown ID or dataset name |
| 404 | `not_found` | Unknown path |
| 405 and others | `http_error` | For example, a method the path doesn't support |
| 409 | `account_mismatch` | The decision's `account` isn't the finding's account |
| 413 | `file_too_large` | An upload is over 1,000,000 bytes |
| 422 | `invalid_request` | Missing, unexpected or wrongly typed fields or parameters; `problems` lists each one as `location: message` |
| 422 | `invalid_input` | CSV content failed validation; `problems` lists every issue |
| 422 | `invalid_csv`, `invalid_encoding` | The file can't be parsed as CSV, or isn't UTF-8 |
| 422 | `invalid_as_of` | `as_of` isn't a real `YYYY-MM-DD` date |
| 422 | `invalid_decision` | `record_decision` rejected the decision value, account, reviewer or rationale |
| 500 | `database_error` | The database file can't be used, for example it isn't SQLite |
| 500 | `internal_error` | Unexpected failure. Details are in the server log only |
| 503 | `database_read_only` | The database file is read-only |

A failed write never changes stored data: the response says "nothing saved" or
"no decision recorded".
