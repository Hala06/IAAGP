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
