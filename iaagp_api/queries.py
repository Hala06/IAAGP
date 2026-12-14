"""Read-only queries behind the API's dashboard, run and finding views.

These only read and count what is already stored. Policy evaluation stays in
review.py, and every write goes through reviewer.py (save_run, record_decision),
so the API has no rules of its own and no way to change stored evidence.
"""
import json
from collections import Counter

from review import REASON_CODES, REASONS
from reviewer import DECISIONS

FINDING_STATUSES = ('undecided', 'decided')

# One row per finding with its latest decision. Decision ids are the insertion
# sequence, so "latest" stays correct when two decisions share a timestamp.
_FINDINGS = """
    SELECT * FROM (
        SELECT f.id, f.run_id, f.record, f.grant_json, f.reasons_json,
               (SELECT d.decision FROM decisions d WHERE d.finding_id = f.id
                ORDER BY d.id DESC LIMIT 1) AS latest_decision,
               (SELECT COUNT(*) FROM decisions d WHERE d.finding_id = f.id) AS decision_count
        FROM findings f
    )"""


def field_text(value):
    """Display value for a grant field. A short CSV row stores missing fields
    as null, the same case the CLI list command shows as blank."""
    return (value or '').strip() if isinstance(value, str) else ''


def reason_fields(descriptions):
    """Stored descriptions plus their stable codes, in the same order. Stored
    data has always held the descriptions, so older databases need no change."""
    return dict(reasons=descriptions, reason_codes=[REASON_CODES.get(d) for d in descriptions])


def finding_row(row):
    grant = json.loads(row['grant_json'])
    return dict(
        id=row['id'], run_id=row['run_id'], record=row['record'],
        account=field_text(grant.get('id')), access=field_text(grant.get('access')),
        **reason_fields(json.loads(row['reasons_json'])),
        latest_decision=row['latest_decision'], decision_count=row['decision_count'],
    )


def find_findings(conn, run_id=None, status=None, decision=None, reason=None, limit=100, offset=0):
    """Findings in ID order, filtered by run, decision status and reason code.
    `decision` matches the latest decision only, i.e. where each finding stands
    now. `reason` matches findings that include that reason among others."""
    where, params = [], []
    if run_id is not None:
        where.append('run_id = ?')
        params.append(run_id)
    if status == 'undecided':
        where.append('latest_decision IS NULL')
    elif status == 'decided':
        where.append('latest_decision IS NOT NULL')
    if decision is not None:
        where.append('latest_decision = ?')
        params.append(decision)
    if reason is not None:
        where.append('EXISTS (SELECT 1 FROM json_each(reasons_json) WHERE value = ?)')
        params.append(REASONS[reason])
    clause = (' WHERE ' + ' AND '.join(where)) if where else ''
    total = conn.execute(f'SELECT COUNT(*) FROM ({_FINDINGS}{clause})', params).fetchone()[0]
    rows = conn.execute(f'{_FINDINGS}{clause} ORDER BY id LIMIT ? OFFSET ?',
                        [*params, limit, offset]).fetchall()
    return total, [finding_row(r) for r in rows]


def _counts(conn, run_id=None):
    sql, params = _FINDINGS, ()
    if run_id is not None:
        sql, params = _FINDINGS + ' WHERE run_id = ?', (run_id,)
    rows = conn.execute(sql, params).fetchall()
    # A finding can have several reasons, so these can add up to more than
    # the number of findings.
    reasons = Counter(r for row in rows for r in json.loads(row['reasons_json']))
    latest = Counter(row['latest_decision'] for row in rows if row['latest_decision'])
    decided = sum(latest.values())
    return dict(
        findings=len(rows), undecided=len(rows) - decided, decided=decided,
        findings_by_reason=dict(sorted(reasons.items(), key=lambda kv: (-kv[1], kv[0]))),
        findings_by_reason_code={code: reasons.get(d, 0) for code, d in REASONS.items()},
        findings_by_latest_decision={d: latest.get(d, 0) for d in DECISIONS},
    )


def _run(conn, row, detail=False):
    counts = _counts(conn, row['id'])
    run = dict(row) | {k: counts[k] for k in ('findings', 'undecided', 'decided')}
    if detail:
        run |= {k: counts[k] for k in ('findings_by_reason', 'findings_by_reason_code',
                                       'findings_by_latest_decision')}
    return run


_RUN_COLUMNS = 'id, review_date, staff_file, grants_file, grants_reviewed, imported_at_utc'


def list_runs(conn):
    """Newest first."""
    rows = conn.execute(f'SELECT {_RUN_COLUMNS} FROM runs ORDER BY id DESC').fetchall()
    return [_run(conn, r) for r in rows]


def get_run(conn, run_id):
    row = conn.execute(f'SELECT {_RUN_COLUMNS} FROM runs WHERE id = ?', (run_id,)).fetchone()
    if row is None:
        raise LookupError(f'No review run with ID {run_id}')
    return _run(conn, row, detail=True)


def summary(conn):
    runs, grants = conn.execute(
        'SELECT COUNT(*), COALESCE(SUM(grants_reviewed), 0) FROM runs').fetchone()
    latest = conn.execute(
        f'SELECT {_RUN_COLUMNS} FROM runs ORDER BY id DESC LIMIT 1').fetchone()
    return dict(
        runs=runs, grants_reviewed=grants,
        decisions_recorded=conn.execute('SELECT COUNT(*) FROM decisions').fetchone()[0],
        latest_run=None if latest is None else _run(conn, latest),
        **_counts(conn),
    )
