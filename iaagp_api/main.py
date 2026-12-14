"""IAAGP - Identity and Access Audit & Governance Platform: local REST API.

A thin layer over the existing review engine (review.py) and reviewer workflow
(reviewer.py). Fictional data only. IAAGP flags grants for human review and
records reviewers' decisions. It never changes anyone's access.

Run locally with:  python -m iaagp_api   (serves http://127.0.0.1:8000)
"""
import argparse
import csv
import io
import os
import re
import sqlite3
import sys
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Literal, Optional

from fastapi import FastAPI, File, Form, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # review.py and reviewer.py live at the repo root
    sys.path.insert(0, str(ROOT))

from review import GRANT_FIELDS, REASONS, STAFF_FIELDS, InputError, read_rows, review  # noqa: E402
from reviewer import (  # noqa: E402
    DECISIONS, SCHEMA_STATEMENTS, AccountMismatch, connect, connect_readonly, database_problem,
    get_finding, is_readonly_error, record_decision, review_date, save_run,
)

from . import queries, schemas  # noqa: E402

NAME = 'IAAGP - Identity and Access Audit & Governance Platform'
VERSION = '0.2.0'
DEFAULT_DB = ROOT / 'iaagp-demo.db'
CLI_DB = ROOT / 'iaagp.db'
MAX_UPLOAD_BYTES = 1_000_000
MAX_PAGE_SIZE = 500
NO_ACCESS_CHANGE = ('Recorded only. IAAGP does not change access: any change must be made '
                    'separately by an authorised person in the system that owns the access.')
NOTICE = ('Fictional data only. Findings are recommendations for human review. '
          'IAAGP records decisions and never changes access permissions.')

# Built-in fictional datasets, importable by name. Paths are relative to the
# repository and are stored exactly as the CLI stores them when run from there.
DATASETS = {
    'sample': ('Fictional fixtures: five grants, one finding for each rule.',
               'data/staff.csv', 'data/grants.csv'),
    'messy': ('Valid but messy: extra spaces and mixed case, compared after normalising.',
              'data/examples/messy_staff.csv', 'data/examples/messy_grants.csv'),
    'invalid': ('Deliberately invalid: shows validation errors and saves nothing.',
                'data/examples/bad_staff.csv', 'data/examples/bad_grants.csv'),
}


class ApiError(Exception):
    def __init__(self, status, code, message, problems=()):
        self.status, self.code, self.message, self.problems = status, code, message, list(problems)


def _error(status, code, message, problems=()):
    return JSONResponse(status_code=status, content={
        'error': {'code': code, 'message': message, 'problems': list(problems)}})


def resolve_db(db_path=None):
    """The API's database: the argument, else $IAAGP_DB, else iaagp-demo.db.
    It refuses the CLI's default iaagp.db so demo work can't change it."""
    db = Path(db_path or os.environ.get('IAAGP_DB') or DEFAULT_DB).resolve()
    same = os.path.normcase(str(db)) == os.path.normcase(str(CLI_DB.resolve()))
    if same or (db.exists() and CLI_DB.exists() and os.path.samefile(db, CLI_DB)):
        raise RuntimeError(f'The API uses a separate demonstration database; refusing {CLI_DB.name}. '
                           'Set IAAGP_DB to another path.')
    return db


# --- database access ---------------------------------------------------------

def _empty_database():
    """In-memory database with the current schema. Reads against a missing or
    empty file use it, so they return empty results and never create a file."""
    conn = sqlite3.connect(':memory:')
    conn.row_factory = sqlite3.Row
    for statement in SCHEMA_STATEMENTS:
        conn.execute(statement)
    return conn


@contextmanager
def reading(db):
    """Read-only connection (SQLite mode=ro): reads can't change the file or
    upgrade an older schema, matching the CLI's list and show."""
    conn = None
    if db.is_file():
        conn = connect_readonly(db)
        try:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        except sqlite3.Error:  # e.g. not a SQLite file
            conn.close()
            raise
        if not {'runs', 'findings', 'decisions'} <= tables:
            conn.close()
            conn = None
    conn = conn or _empty_database()
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def writing(db):
    """Writable connection. The writes themselves (reviewer.save_run and
    reviewer.record_decision) each run in one transaction that also installs
    the evidence-protection triggers."""
    conn = connect(db)
    try:
        yield conn
    finally:
        conn.close()


# --- input helpers -----------------------------------------------------------

def parse_as_of(text):
    """Same strict YYYY-MM-DD check as the CLI's --as-of. Default: today (local)."""
    if text is None or not text.strip():
        return date.today()
    try:
        return review_date(text.strip())
    except argparse.ArgumentTypeError as e:
        raise ApiError(422, 'invalid_as_of', f'as_of: {e}. Nothing saved.') from None


def upload_name(filename, fallback):
    """Stored source label for an uploaded file: its base name, marked as an upload."""
    base = re.split(r'[\\/]', filename or '')[-1]
    base = re.sub(r'[\x00-\x1f\x7f]', '', base).strip()[:100] or fallback
    return f'upload:{base}'


def decode(data, name):
    try:
        return data.decode('utf-8-sig')
    except UnicodeDecodeError:
        raise ApiError(422, 'invalid_encoding',
                       f'{name} is not UTF-8 text. Nothing saved.') from None


def _rows(text, fields, name):
    try:
        return read_rows(io.StringIO(text, newline=''), fields, name)
    except csv.Error as e:
        raise ApiError(422, 'invalid_csv', f'{name} could not be read as CSV: {e}. Nothing saved.') from None


def import_sources(db, staff_name, staff_text, grants_name, grants_text, asof):
    """Validate and review both files with review.py, then save the run with
    reviewer.save_run (one transaction). Invalid input never opens the database."""
    try:
        results = review(_rows(staff_text, STAFF_FIELDS, staff_name),
                         _rows(grants_text, GRANT_FIELDS, grants_name),
                         asof, staff_name, grants_name)
    except InputError as e:
        raise ApiError(422, 'invalid_input', 'Input error - nothing saved.', e.problems) from None
    with writing(db) as conn:
        run_id = save_run(conn, staff_name, grants_name, asof, results)
        run = queries.get_run(conn, run_id)
    return dict(run=run, message=(
        f"Saved run {run_id} (review date {run['review_date']}): {run['grants_reviewed']} grants "
        f"reviewed, {run['findings']} findings. Findings are recommendations for human review."))


def _decisions(rows):
    return [dict(d, sequence=n, reviewer_verified=False) for n, d in enumerate(rows, 1)]


def finding_detail(f):
    grant = f['grant']
    return dict(
        id=f['id'], run_id=f['run_id'], record=f['record'],
        account=queries.field_text(grant.get('id')), access=queries.field_text(grant.get('access')),
        review_date=f['review_date'], staff_file=f['staff_file'], grants_file=f['grants_file'],
        imported_at_utc=f['imported_at_utc'], **queries.reason_fields(f['reasons']),
        evidence=dict(grant=grant, owner=f['owner']),
        latest_decision=f['decisions'][-1]['decision'] if f['decisions'] else None,
        decisions=_decisions(f['decisions']),
    )


# --- application -------------------------------------------------------------

def errors(*statuses):
    """OpenAPI entries for the error statuses a route can return. All use the
    shared error shape. 500 (database_error, internal_error) is added to every route."""
    return {s: {'model': schemas.ErrorResponse} for s in statuses}


def create_app(db_path=None):
    db = resolve_db(db_path)
    app = FastAPI(
        title=NAME, version=VERSION, responses=errors(500),
        # operationId = the function name (list_findings, decide, ...), which
        # gives readable names in generated TypeScript clients.
        generate_unique_id_function=lambda route: route.name,
        description=('Local API for reviewing **fictional** access grants. Findings are '
                     'recommendations for human review. Decisions are recorded with a '
                     '**self-reported** reviewer name; IAAGP never changes access permissions.'),
    )
    app.state.db = db

    @app.exception_handler(ApiError)
    async def api_error(_request: Request, e: ApiError):
        return _error(e.status, e.code, e.message, e.problems)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, e: RequestValidationError):
        problems = []
        for err in e.errors():
            where = '.'.join(str(p) for p in err['loc'] if p != 'body') or 'request'
            problems.append(f"{where}: {err['msg']}")
        return _error(422, 'invalid_request', 'The request is missing fields or has invalid values.',
                      problems)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_request: Request, e: StarletteHTTPException):
        return _error(e.status_code, 'not_found' if e.status_code == 404 else 'http_error', str(e.detail))

    @app.exception_handler(sqlite3.Error)
    async def database_error(_request: Request, e: sqlite3.Error):
        if isinstance(e, sqlite3.OperationalError) and is_readonly_error(e):
            return _error(503, 'database_read_only',
                          'The database is read-only. Nothing saved.')
        problem = database_problem(e, db.name, 'IAAGP_DB setting')
        return _error(500, 'database_error', problem or f'Database error: {e}. Nothing saved.')

    @app.exception_handler(Exception)
    async def internal_error(_request: Request, _e: Exception):
        # Anything unexpected still gets the documented shape. Details stay in
        # the server log, not in the response.
        return _error(500, 'internal_error', 'Unexpected server error. Nothing saved.')

    # --- information ---

    @app.get('/api/health', response_model=schemas.Health, tags=['info'])
    def health():
        return dict(status='ok', database=db.name, database_exists=db.is_file())

    @app.get('/api/meta', response_model=schemas.Meta, tags=['info'])
    def meta():
        return dict(name=NAME, version=VERSION, decisions=list(DECISIONS),
                    finding_statuses=list(queries.FINDING_STATUSES),
                    finding_reasons=[dict(code=c, description=d) for c, d in REASONS.items()],
                    max_page_size=MAX_PAGE_SIZE,
                    reviewer_identity='Self-reported. There is no login, so a reviewer name is a label, not proof of identity.',
                    notice=NOTICE)

    @app.get('/api/summary', response_model=schemas.Summary, tags=['dashboard'])
    def summary():
        with reading(db) as conn:
            return queries.summary(conn)

    # --- runs and imports ---

    @app.get('/api/runs', response_model=list[schemas.Run], tags=['runs'])
    def list_runs():
        with reading(db) as conn:
            return queries.list_runs(conn)

    @app.get('/api/runs/{run_id}', response_model=schemas.RunDetail, tags=['runs'], responses=errors(404, 422))
    def get_run(run_id: int):
        with reading(db) as conn:
            try:
                return queries.get_run(conn, run_id)
            except LookupError as e:
                raise ApiError(404, 'run_not_found', str(e)) from None

    @app.post('/api/runs', response_model=schemas.ImportResult, status_code=201, tags=['runs'], responses=errors(413, 422, 503),
              summary='Import uploaded staff and grants CSV files as a new run')
    def import_upload(staff_file: UploadFile = File(...), grants_file: UploadFile = File(...),
                      as_of: Optional[str] = Form(None)):
        asof = parse_as_of(as_of)
        texts = []
        for upload, fallback in ((staff_file, 'staff.csv'), (grants_file, 'grants.csv')):
            name = upload_name(upload.filename, fallback)
            data = upload.file.read(MAX_UPLOAD_BYTES + 1)
            if len(data) > MAX_UPLOAD_BYTES:
                raise ApiError(413, 'file_too_large',
                               f'{name} is larger than {MAX_UPLOAD_BYTES} bytes. Nothing saved.')
            texts.append((name, decode(data, name)))
        (staff_name, staff_text), (grants_name, grants_text) = texts
        return import_sources(db, staff_name, staff_text, grants_name, grants_text, asof)

    @app.get('/api/datasets', response_model=list[schemas.Dataset], tags=['runs'])
    def list_datasets():
        return [dict(name=n, description=d, staff_file=s, grants_file=g)
                for n, (d, s, g) in DATASETS.items()]

    @app.post('/api/datasets/{name}/import', response_model=schemas.ImportResult, status_code=201,
              tags=['runs'], responses=errors(404, 422, 503), summary='Import a built-in fictional dataset as a new run')
    def import_dataset(name: str, body: Optional[schemas.DatasetImportIn] = None):
        if name not in DATASETS:
            raise ApiError(404, 'dataset_not_found',
                           f"No dataset named {name!r}. Available: {', '.join(DATASETS)}")
        asof = parse_as_of(body.as_of if body else None)
        _, staff, grants = DATASETS[name]
        staff_text = (ROOT / staff).read_text(encoding='utf-8-sig')
        grants_text = (ROOT / grants).read_text(encoding='utf-8-sig')
        return import_sources(db, staff, staff_text, grants, grants_text, asof)

    # --- findings and decisions ---

    @app.get('/api/findings', response_model=schemas.FindingPage, tags=['findings'], responses=errors(422))
    def list_findings(
        run_id: Optional[int] = Query(None, description='Only findings from this run.'),
        status: Optional[Literal['undecided', 'decided']] = Query(
            None, description='Whether the finding has any decision yet.'),
        decision: Optional[Literal[DECISIONS]] = Query(  # type: ignore[valid-type]
            None, description='Only findings whose latest decision is this.'),
        reason: Optional[schemas.ReasonCode] = Query(  # type: ignore[valid-type]
            None, description='Only findings that include this reason. ' + schemas.REASON_CODE_HELP),
        limit: int = Query(100, ge=1, le=MAX_PAGE_SIZE),
        offset: int = Query(0, ge=0),
    ):
        with reading(db) as conn:
            total, items = queries.find_findings(conn, run_id, status, decision, reason, limit, offset)
        return dict(total=total, limit=limit, offset=offset, items=items)

    def _finding(conn, finding_id):
        try:
            return get_finding(conn, finding_id)
        except LookupError as e:
            raise ApiError(404, 'finding_not_found', str(e)) from None

    @app.get('/api/findings/{finding_id}', response_model=schemas.FindingDetail,
             tags=['findings'], responses=errors(404, 422))
    def show_finding(finding_id: int):
        with reading(db) as conn:
            return finding_detail(_finding(conn, finding_id))

    @app.get('/api/findings/{finding_id}/decisions', response_model=schemas.DecisionHistory,
             tags=['findings'], responses=errors(404, 422), summary='Decision history, oldest first')
    def decision_history(finding_id: int):
        with reading(db) as conn:
            f = finding_detail(_finding(conn, finding_id))
        return dict(finding_id=finding_id, account=f['account'], decisions=f['decisions'])

    @app.post('/api/findings/{finding_id}/decisions', response_model=schemas.DecisionRecorded,
              status_code=201, tags=['findings'], responses=errors(404, 409, 422, 503),
              summary='Append a decision (validated by the same code as the CLI)')
    def decide(finding_id: int, body: schemas.DecisionIn):
        if not db.is_file():  # connect() would otherwise create an empty database
            raise ApiError(404, 'finding_not_found', f'No finding with ID {finding_id}')
        with writing(db) as conn:
            try:
                account, _ = record_decision(conn, finding_id, body.account, body.decision,
                                             body.reviewer, body.rationale)
            except AccountMismatch as e:
                raise ApiError(409, 'account_mismatch', (
                    f'Account mismatch: finding {e.finding_id} is for account {e.expected!r}, '
                    f'not {e.given!r}. No decision recorded. Check the finding before deciding.')) from None
            except LookupError as e:
                raise ApiError(404, 'finding_not_found', str(e)) from None
            except ValueError as e:
                raise ApiError(422, 'invalid_decision', f'{e}. No decision recorded.') from None
            history = _decisions(get_finding(conn, finding_id)['decisions'])
        return dict(finding_id=finding_id, account=account, decision=history[-1],
                    history_length=len(history), notice=NO_ACCESS_CHANGE)

    return app


app = create_app()
