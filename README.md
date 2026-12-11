# IAAGP — Identity and Access Governance Platform

A portfolio project for reviewing **synthetic** employee and access records,
flagging discrepancies against a fictional access policy, and (later) tracking
reviewer decisions. Relates to IAM and GRC.

All data is fictional. Findings are recommendations that need a person to review them.

## Current rules

| Finding | Trigger |
|---|---|
| Unknown owner | Grant's `id` isn't in the staff file |
| Owner not confirmed active | Staff `status` is not `active` |
| Admin outside approved IT role | `access=admin` and owner `role` isn't `IT` |
| Expired grant | `expires` date is before the review date |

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
| Blank `id` (staff or grant) | Input error |
| Duplicate staff `id` after trimming | Input error |
| `expires` not `YYYY-MM-DD` or not a real date | Input error, naming the file, record, field and expected format |
| Blank `expires` | Allowed (no expiry) |
| Grant `id` not found in staff | Valid. Reported as an **Unknown owner** finding |

Normalisation is used only for comparisons:

- Surrounding whitespace is trimmed from every field.
- `status`, `role` and `access` are compared case-insensitively.
- IDs stay **case-sensitive**: `E001` and `e001` are different people.
- The report shows the **original** values, spaces and case included, as evidence.

**Positions are CSV record numbers, not physical line numbers.** The header is
record 1. Blank lines are skipped, and a quoted field that spans several lines
is still one record. So in a file with blank or multiline rows, "record 4" may
sit on a later line in a text editor. The JSON report's `row` key uses the same
numbering. The name `row` is kept for compatibility.

Try `data/examples/messy_*.csv` (valid but messy) and `data/examples/bad_*.csv`
(invalid).
