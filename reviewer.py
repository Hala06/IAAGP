"""Reviewer workflow: save a CSV review as a run in SQLite, then record decisions.

  python reviewer.py import STAFF.csv GRANTS.csv [--as-of YYYY-MM-DD]
  python reviewer.py list [--run N]
  python reviewer.py show FINDING_ID
  python reviewer.py decide FINDING_ID --account ID --decision DECISION --reviewer NAME --rationale TEXT

--db PATH (default iaagp.db) goes before the subcommand, for example
  python reviewer.py --db demo.db list
Only import creates a database. Fictional data only.
Reviewer names are self-reported: there is no login, so a name is not verified.
Part of IAAGP - Identity and Access Audit & Governance Platform.
"""
import argparse
import json
import os
import sqlite3
import sys
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path

from review import GRANT_FIELDS, ISO_DATE, STAFF_FIELDS, InputError, load, review

DECISIONS = ('Recommend revocation', 'Accept exception', 'Escalate')

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id               INTEGER PRIMARY KEY,
    review_date      TEXT NOT NULL,
    staff_file       TEXT NOT NULL,
    grants_file      TEXT NOT NULL,
    grants_reviewed  INTEGER NOT NULL,
    imported_at_utc  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS findings (
    id            INTEGER PRIMARY KEY,
    run_id        INTEGER NOT NULL REFERENCES runs(id),
    record        INTEGER NOT NULL,   -- CSV record number in the grants file
    grant_json    TEXT NOT NULL,      -- original grant row, untrimmed
    owner_json    TEXT,               -- original staff row, or NULL if unknown owner
    reasons_json  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS decisions (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    finding_id              INTEGER NOT NULL REFERENCES findings(id),
    decision                TEXT NOT NULL,
    reviewer_self_reported  TEXT NOT NULL,
    rationale               TEXT NOT NULL,
    decided_at_utc          TEXT NOT NULL
);
-- The application only ever inserts runs, findings and decisions. These
-- triggers stop accidental edits through SQL too, but anyone who can write
-- the file can drop them. write_transaction() runs these statements at the start
-- of every import and decision, so IF NOT EXISTS also adds missing triggers to
-- databases made before them, in the same transaction as that write.
CREATE TRIGGER IF NOT EXISTS decisions_no_update BEFORE UPDATE ON decisions
    BEGIN SELECT RAISE(ABORT, 'decision history is append-only'); END;
CREATE TRIGGER IF NOT EXISTS decisions_no_delete BEFORE DELETE ON decisions
    BEGIN SELECT RAISE(ABORT, 'decision history is append-only'); END;
CREATE TRIGGER IF NOT EXISTS findings_no_update BEFORE UPDATE ON findings
    BEGIN SELECT RAISE(ABORT, 'imported findings are read-only'); END;
CREATE TRIGGER IF NOT EXISTS findings_no_delete BEFORE DELETE ON findings
    BEGIN SELECT RAISE(ABORT, 'imported findings are read-only'); END;
CREATE TRIGGER IF NOT EXISTS runs_no_update BEFORE UPDATE ON runs
    BEGIN SELECT RAISE(ABORT, 'imported runs are read-only'); END;
CREATE TRIGGER IF NOT EXISTS runs_no_delete BEFORE DELETE ON runs
    BEGIN SELECT RAISE(ABORT, 'imported runs are read-only'); END;
"""


def utc_now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _split_statements(script):
    """Split SCHEMA into single statements (trigger bodies contain semicolons)."""
    statements, buffer = [], ''
    for line in script.splitlines(keepends=True):
        buffer += line
        if sqlite3.complete_statement(buffer):
            statements.append(buffer.strip())
            buffer = ''
    assert not buffer.strip(), 'SCHEMA ends with an incomplete statement'
    return statements


SCHEMA_STATEMENTS = _split_statements(SCHEMA)


def connect(path):
    """Writable connection for import and decide. It runs no schema setup:
    write_transaction() installs the schema together with the change it protects.
    isolation_level=None means transactions are only the ones we start."""
    conn = sqlite3.connect(path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys = ON')
    return conn


def connect_readonly(path):
    """Read-only connection for list and show. mode=ro never creates a missing
    file and SQLite refuses every write, so reading can't change the database."""
    conn = sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True)
    conn.row_factory = sqlite3.Row
    return conn


@contextmanager
def write_transaction(conn):
    """One IMMEDIATE transaction that first brings the schema up to date (tables
    and all six triggers), then runs the caller's writes. Any exception rolls
    everything back, so a failed upgrade can't leave some triggers installed,
    and a rejected write leaves an older database without the upgrade."""
    conn.execute('BEGIN IMMEDIATE')
    try:
        for statement in SCHEMA_STATEMENTS:
            conn.execute(statement)
        yield
    except BaseException:
        if conn.in_transaction:
            conn.execute('ROLLBACK')
        raise
    conn.execute('COMMIT')


def is_readonly_error(error):
    """True only for SQLite's 'attempt to write a readonly database' family."""
    code = getattr(error, 'sqlite_errorcode', None)  # Python 3.11+
    if code is None:
        return 'readonly database' in str(error)
    return code & 0xFF == getattr(sqlite3, 'SQLITE_READONLY', 8)


def database_problem(error, path, setting='--db path'):
    """A clear message when `path` can't be used as an IAAGP database, or None
    for any other SQLite error so its real cause is kept. `setting` names what
    the user should check."""
    code = getattr(error, 'sqlite_errorcode', None)
    unusable = (getattr(sqlite3, 'SQLITE_NOTADB', 26), getattr(sqlite3, 'SQLITE_CORRUPT', 11))
    text = str(error)
    if (code is not None and code & 0xFF in unusable) or 'file is not a database' in text:
        return (f'{path} is not a usable IAAGP database (SQLite says: {text}). '
                f'Check the {setting}: it should be a file created by an import. Nothing was changed.')
    if 'no such table' in text:
        return (f'{path} is a SQLite file but not an IAAGP database (it has no review tables). '
                f'Check the {setting}, or run an import first. Nothing was changed.')
    return None


def review_files(staff_path, grants_path, asof):
    """Read and validate both CSV files. Touches no database.
    Raises InputError for invalid content and OSError for unreadable files."""
    return review(load(staff_path, STAFF_FIELDS), load(grants_path, GRANT_FIELDS),
                  asof, str(staff_path), str(grants_path))


def import_run(conn, staff_path, grants_path, asof):
    """Review the CSV files and save the run. Returns the new run ID."""
    return save_run(conn, staff_path, grants_path, asof,
                    review_files(staff_path, grants_path, asof))


def save_run(conn, staff_path, grants_path, asof, results):
    """Save an already validated review. The schema upgrade and the inserts
    share one transaction, so a failure part-way saves nothing."""
    with write_transaction(conn):
        run_id = conn.execute(
            'INSERT INTO runs (review_date, staff_file, grants_file, grants_reviewed, imported_at_utc)'
            ' VALUES (?, ?, ?, ?, ?)',
            (asof.isoformat(), str(staff_path), str(grants_path), len(results), utc_now()),
        ).lastrowid
        conn.executemany(
            'INSERT INTO findings (run_id, record, grant_json, owner_json, reasons_json)'
            ' VALUES (?, ?, ?, ?, ?)',
            [(run_id, r['row'], json.dumps(r['grant']),
              None if r['owner'] is None else json.dumps(r['owner']), json.dumps(r['review']))
             for r in results if r['review']],
        )
    return run_id


def list_findings(conn, run_id=None):
    sql = """
        SELECT f.id, f.run_id, f.record, f.grant_json, f.reasons_json,
               (SELECT d.decision FROM decisions d WHERE d.finding_id = f.id
                ORDER BY d.id DESC LIMIT 1) AS latest_decision
        FROM findings f {where} ORDER BY f.id"""
    if run_id is None:
        return conn.execute(sql.format(where='')).fetchall()
    return conn.execute(sql.format(where='WHERE f.run_id = ?'), (run_id,)).fetchall()


def get_finding(conn, finding_id):
    f = conn.execute(
        'SELECT f.*, r.review_date, r.staff_file, r.grants_file, r.imported_at_utc'
        ' FROM findings f JOIN runs r ON r.id = f.run_id WHERE f.id = ?', (finding_id,),
    ).fetchone()
    if f is None:
        raise LookupError(f'No finding with ID {finding_id}')
    decisions = conn.execute(
        # id is the insertion sequence: it orders decisions even when two share
        # the same one-second UTC timestamp.
        'SELECT decision, reviewer_self_reported, rationale, decided_at_utc'
        ' FROM decisions WHERE finding_id = ? ORDER BY id', (finding_id,),
    ).fetchall()
    return dict(
        id=f['id'], run_id=f['run_id'], record=f['record'], review_date=f['review_date'],
        staff_file=f['staff_file'], grants_file=f['grants_file'], imported_at_utc=f['imported_at_utc'],
        grant=json.loads(f['grant_json']),
        owner=None if f['owner_json'] is None else json.loads(f['owner_json']),
        reasons=json.loads(f['reasons_json']),
        decisions=[dict(d) for d in decisions],
    )


class AccountMismatch(ValueError):
    """The reviewer named a different account from the one the finding is about.
    The attributes let callers other than the CLI word their own message."""

    def __init__(self, finding_id, expected, given):
        self.finding_id, self.expected, self.given = finding_id, expected, given
        super().__init__(
            f'Account mismatch: finding {finding_id} is for account {expected!r}, '
            f'not {given!r}. No decision recorded. '
            f'Run "list" and "show {finding_id}" to check the target.')


def record_decision(conn, finding_id, account, decision, reviewer, rationale):
    """Append a decision and return the finding's account ID. Earlier decisions
    are never changed. `account` must match the finding's grant ID (trimmed,
    case-sensitive), so a decision can't land on the wrong finding by mistake.
    The grant ID is used, not the owner, so this works for unknown owners too."""
    canonical = {d.casefold(): d for d in DECISIONS}.get((decision or '').strip().casefold())
    if canonical is None:
        raise ValueError(f"Decision must be one of: {', '.join(DECISIONS)}")
    account = (account or '').strip()
    reviewer, rationale = (reviewer or '').strip(), (rationale or '').strip()
    if not account:
        raise ValueError('Account ID is required')
    if not reviewer:
        raise ValueError('Reviewer name is required')
    if not rationale:
        raise ValueError('Rationale is required and cannot be blank')
    # The lookup, account check, schema upgrade and insert share one transaction:
    # a rejected decision rolls back the upgrade too and leaves no changes.
    with write_transaction(conn):
        row = conn.execute('SELECT grant_json FROM findings WHERE id = ?', (finding_id,)).fetchone()
        if row is None:
            raise LookupError(f'No finding with ID {finding_id}')
        stored = json.loads(row['grant_json'])['id'].strip()
        if account != stored:
            raise AccountMismatch(finding_id, stored, account)
        conn.execute(
            'INSERT INTO decisions (finding_id, decision, reviewer_self_reported, rationale, decided_at_utc)'
            ' VALUES (?, ?, ?, ?, ?)',
            (finding_id, canonical, reviewer, rationale, utc_now()),
        )
    return stored, canonical


# --- command line ------------------------------------------------------------

def review_date(text):
    if not ISO_DATE.fullmatch(text):
        raise argparse.ArgumentTypeError(f'{text!r} is not a date as YYYY-MM-DD')
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f'{text!r} is not a real date') from None


def print_finding(f):
    print(f"Finding {f['id']} (run {f['run_id']}, grants record {f['record']})")
    print(f"Review date: {f['review_date']}    Imported (UTC): {f['imported_at_utc']}")
    print(f"Source files: {f['staff_file']}, {f['grants_file']}")
    print('Findings:')
    for reason in f['reasons']:
        print(f'  - {reason}')
    print('Evidence (original values as imported):')
    print(f"  grant: {json.dumps(f['grant'])}")
    print(f"  owner: {json.dumps(f['owner'])}")
    print(f"Decision history ({len(f['decisions'])}, oldest first):")
    if not f['decisions']:
        print('  (none)')
    for n, d in enumerate(f['decisions'], 1):
        print(f"  {n}. {d['decided_at_utc']}  {d['decision']}")
        print(f"     Reviewer (self-reported): {d['reviewer_self_reported']}")
        print(f"     Rationale: {d['rationale']}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--db', default='iaagp.db', help='SQLite file (default: iaagp.db)')
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('import', help='review CSV files and save the run')
    p.add_argument('staff')
    p.add_argument('grants')
    p.add_argument('--as-of', type=review_date, default=date.today(),
                   help='review date as YYYY-MM-DD (default: today)')
    p = sub.add_parser('list', help='list saved findings')
    p.add_argument('--run', type=int)
    p = sub.add_parser('show', help='show one finding with its evidence and decisions')
    p.add_argument('finding', type=int)
    p = sub.add_parser('decide', help='append a decision to a finding')
    p.add_argument('finding', type=int)
    p.add_argument('--account', required=True,
                   help="the finding's grant account ID, to confirm the target (see list/show)")
    p.add_argument('--decision', required=True, help=' | '.join(DECISIONS))
    p.add_argument('--reviewer', required=True, help='your name (self-reported, not verified)')
    p.add_argument('--rationale', required=True)
    args = parser.parse_args(argv)

    if args.command == 'import':
        # Read and validate both CSV files before opening the database, so a
        # bad or missing file never creates a database or changes an existing one.
        try:
            results = review_files(args.staff, args.grants, args.as_of)
        except InputError as e:
            print('Input error - nothing saved:', file=sys.stderr)
            for problem in e.problems:
                print('  ' + problem, file=sys.stderr)
            return 2
        except OSError as e:
            print(f'Error: cannot read {e.filename}: {e.strerror}. Nothing saved.', file=sys.stderr)
            return 1
        except ValueError as e:  # e.g. a file that is not UTF-8 text
            print(f'Error: {e}. Nothing saved.', file=sys.stderr)
            return 1
    elif not os.path.isfile(args.db):
        # sqlite3.connect would silently create an empty database here.
        print(f'Error: database not found: {args.db} (no file was created). '
              'Check the path, or run import first. --db goes before the subcommand.',
              file=sys.stderr)
        return 1

    conn = None
    try:
        # list and show only read. They open read-only and never upgrade the schema.
        conn = connect_readonly(args.db) if args.command in ('list', 'show') else connect(args.db)
        if args.command == 'import':
            run_id = save_run(conn, args.staff, args.grants, args.as_of, results)
            n = len(list_findings(conn, run_id))
            total = conn.execute('SELECT grants_reviewed FROM runs WHERE id = ?', (run_id,)).fetchone()[0]
            print(f'Saved run {run_id} (review date {args.as_of}): {total} grants reviewed, {n} findings.')
        elif args.command == 'list':
            rows = list_findings(conn, args.run)  # before the header, so an error prints alone
            print(f"{'ID':<4}{'RUN':<5}{'RECORD':<8}{'GRANT':<17}{'FINDINGS':<56}LATEST DECISION")
            for row in rows:
                g = json.loads(row['grant_json'])
                # A short CSV row stores missing fields as null. Display them as
                # blank; show still prints the stored evidence unchanged.
                grant = f"{(g.get('id') or '').strip()} {(g.get('access') or '').strip()}".strip()
                reasons = '; '.join(json.loads(row['reasons_json']))
                print(f"{row['id']:<4}{row['run_id']:<5}{row['record']:<8}{grant:<17}{reasons:<56}"
                      f"{row['latest_decision'] or '(none)'}")
        elif args.command == 'show':
            print_finding(get_finding(conn, args.finding))
        elif args.command == 'decide':
            account, decision = record_decision(conn, args.finding, args.account,
                                                args.decision, args.reviewer, args.rationale)
            print(f'Recorded for finding {args.finding}, account {account}: {decision}')
    except (LookupError, ValueError) as e:
        print(f'Error: {e}', file=sys.stderr)
        return 1
    except sqlite3.DatabaseError as e:  # includes OperationalError
        if isinstance(e, sqlite3.OperationalError) and is_readonly_error(e):
            print(f'Error: cannot write to {args.db}: the database is read-only. Nothing saved.',
                  file=sys.stderr)
            return 1
        problem = database_problem(e, args.db)
        if problem is None:
            raise  # keep the real cause of any other SQLite failure
        print(f'Error: {problem}', file=sys.stderr)
        return 1
    finally:
        if conn is not None:
            conn.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
