"""API tests. Every test uses its own temporary database; iaagp.db is never opened."""
import json
import re
import sqlite3
import subprocess
import sys
import warnings
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
with warnings.catch_warnings():  # Starlette's TestClient warns about its httpx dependency
    warnings.simplefilter("ignore")
    from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from iaagp_api import main as api  # noqa: E402
from test_reviewer import (  # noqa: E402
    ALL_TRIGGERS, EDITS, LEGACY_TRIGGERS, MISSING, WHY_ESCALATE, file_state, make_pre_change_db,
    make_readonly, save_short_row_run, snapshot, triggers,
)

ASOF = "2026-12-10"
STAFF_CSV = (ROOT / "data/staff.csv").read_bytes()
GRANTS_CSV = (ROOT / "data/grants.csv").read_bytes()
GOOD = dict(account="E002", decision="Escalate", reviewer="Reviewer (demo)", rationale=WHY_ESCALATE)
UTC = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")


@pytest.fixture
def db(tmp_path):
    return tmp_path / "api.db"


@pytest.fixture
def client(db):
    return TestClient(api.create_app(db))


def import_sample(client, as_of=ASOF):
    r = client.post("/api/datasets/sample/import", json={"as_of": as_of})
    assert r.status_code == 201, r.text
    return r.json()


def upload(client, staff=STAFF_CSV, grants=GRANTS_CSV, as_of=ASOF,
           names=("staff.csv", "grants.csv")):
    data = {} if as_of is None else {"as_of": as_of}
    return client.post("/api/runs", data=data, files={
        "staff_file": (names[0], staff, "text/csv"),
        "grants_file": (names[1], grants, "text/csv")})


def error(r, status, code):
    assert r.status_code == status, r.text
    body = r.json()["error"]
    assert body["code"] == code
    assert body["message"]
    return body


def cli(db, *args):
    """The real CLI, run from the repo root so file names are stored as the API stores them."""
    return subprocess.run([sys.executable, "reviewer.py", "--db", str(db), *map(str, args)],
                          capture_output=True, text=True, cwd=ROOT)


# --- empty database ---------------------------------------------------------------

def test_empty_database_reads_are_empty_and_create_no_file(client, db):
    summary = client.get("/api/summary").json()
    assert summary == {
        "runs": 0, "grants_reviewed": 0, "findings": 0, "undecided": 0, "decided": 0,
        "decisions_recorded": 0, "findings_by_reason": {},
        "findings_by_reason_code": {"unknown_owner": 0, "owner_not_active": 0,
                                    "admin_outside_it": 0, "expired_grant": 0},
        "findings_by_latest_decision": {"Recommend revocation": 0, "Accept exception": 0, "Escalate": 0},
        "latest_run": None}
    assert client.get("/api/runs").json() == []
    assert client.get("/api/findings").json() == {"total": 0, "limit": 100, "offset": 0, "items": []}
    error(client.get("/api/runs/1"), 404, "run_not_found")
    error(client.get("/api/findings/1"), 404, "finding_not_found")
    error(client.get("/api/findings/1/decisions"), 404, "finding_not_found")
    error(client.post("/api/findings/1/decisions", json=GOOD), 404, "finding_not_found")
    assert client.get("/api/health").json() == {
        "status": "ok", "database": "api.db", "database_exists": False}
    assert not db.exists()


def test_zero_byte_database_file_reads_as_empty_and_is_not_changed(client, db):
    db.write_bytes(b"")
    before = file_state(db)
    assert client.get("/api/summary").json()["runs"] == 0
    assert client.get("/api/findings").json()["total"] == 0
    error(client.post("/api/findings/1/decisions", json=GOOD), 404, "finding_not_found")
    assert db.read_bytes() == before[0]  # the rejected decision rolled back its schema setup


# --- dashboard ----------------------------------------------------------------------

def test_dashboard_totals_match_the_fixtures(client):
    import_sample(client)
    s = client.get("/api/summary").json()
    # data/grants.csv has five grants. E001 (IT admin) is clean; the other four
    # each trigger exactly one rule as of 2026-12-10.
    assert (s["runs"], s["grants_reviewed"], s["findings"], s["undecided"], s["decided"],
            s["decisions_recorded"]) == (1, 5, 4, 4, 0, 0)
    assert s["findings_by_reason"] == {
        "Admin outside approved IT role": 1, "Expired grant": 1,
        "Owner not confirmed active": 1, "Unknown owner": 1}
    assert s["latest_run"]["id"] == 1

    assert client.post("/api/findings/1/decisions", json=GOOD).status_code == 201
    assert client.post("/api/findings/1/decisions", json=GOOD | {
        "decision": "Recommend revocation", "rationale": "Fictional manager response (demo)."}
    ).status_code == 201
    import_sample(client)  # a second run of the same files
    s = client.get("/api/summary").json()
    assert (s["runs"], s["grants_reviewed"], s["findings"], s["undecided"], s["decided"],
            s["decisions_recorded"]) == (2, 10, 8, 7, 1, 2)
    assert s["findings_by_latest_decision"] == {
        "Recommend revocation": 1, "Accept exception": 0, "Escalate": 0}  # latest only
    assert s["latest_run"]["id"] == 2


def test_multiple_reasons_count_once_per_reason(client):
    staff = b"id,status,role\nE010,left,Sales\n"
    grants = b"id,access,expires\nE010,admin,2026-01-01\n"
    assert upload(client, staff, grants).status_code == 201
    s = client.get("/api/summary").json()
    assert s["findings"] == 1
    assert s["findings_by_reason"] == {
        "Admin outside approved IT role": 1, "Expired grant": 1, "Owner not confirmed active": 1}


# --- runs and imports ---------------------------------------------------------------

def test_dataset_import_returns_the_run(client):
    body = import_sample(client)
    run = body["run"]
    assert (run["id"], run["review_date"], run["staff_file"], run["grants_file"]) == (
        1, ASOF, "data/staff.csv", "data/grants.csv")
    assert (run["grants_reviewed"], run["findings"], run["undecided"]) == (5, 4, 4)
    assert UTC.fullmatch(run["imported_at_utc"])
    assert "human review" in body["message"]


def test_runs_list_newest_first_and_run_detail(client):
    import_sample(client)
    client.post("/api/datasets/messy/import", json={"as_of": ASOF})
    runs = client.get("/api/runs").json()
    assert [r["id"] for r in runs] == [2, 1]
    assert runs[0]["staff_file"] == "data/examples/messy_staff.csv"
    detail = client.get("/api/runs/1").json()
    assert detail["findings"] == 4
    assert sum(detail["findings_by_reason"].values()) == 4
    error(client.get("/api/runs/99"), 404, "run_not_found")
    error(client.get("/api/runs/abc"), 422, "invalid_request")


def test_upload_import_matches_dataset_import(client):
    import_sample(client)
    r = upload(client, names=("C:\\fake\\dir/staff.csv", "grants.csv"))
    assert r.status_code == 201, r.text
    run = r.json()["run"]
    assert (run["staff_file"], run["grants_file"]) == ("upload:staff.csv", "upload:grants.csv")
    a = client.get("/api/findings", params={"run_id": 1}).json()["items"]
    b = client.get("/api/findings", params={"run_id": 2}).json()["items"]
    strip = lambda items: [{k: v for k, v in f.items() if k not in ("id", "run_id")} for f in items]
    assert strip(a) == strip(b)


def test_upload_accepts_byte_order_mark_and_defaults_to_today(client):
    r = upload(client, staff=b"\xef\xbb\xbf" + STAFF_CSV, as_of=None)
    assert r.status_code == 201, r.text
    from datetime import date
    assert r.json()["run"]["review_date"] == date.today().isoformat()


def test_datasets_are_listed_and_unknown_names_refused(client, db):
    assert [d["name"] for d in client.get("/api/datasets").json()] == ["sample", "messy", "invalid"]
    error(client.post("/api/datasets/../../etc/import", json={}), 404, "not_found")
    error(client.post("/api/datasets/nope/import", json={}), 404, "dataset_not_found")
    assert not db.exists()


INVALID_UPLOADS = [
    ("invalid content",
     dict(staff=(ROOT / "data/examples/bad_staff.csv").read_bytes(),
          grants=(ROOT / "data/examples/bad_grants.csv").read_bytes()),
     422, "invalid_input",
     ["upload:staff.csv record 3, field 'id': duplicate staff ID 'E001' (first seen on record 2)",
      "upload:grants.csv record 2, field 'expires': got '10/12/2026', expected a date as YYYY-MM-DD or blank",
      "upload:grants.csv record 3, field 'id': grant owner ID is blank",
      "upload:grants.csv record 4, field 'expires': got '2026-02-30', expected a date as YYYY-MM-DD or blank"]),
    ("missing column", dict(staff=b"id,status\nE001,active\n"), 422, "invalid_input",
     ["upload:staff.csv: missing required column(s): role"]),
    ("empty file", dict(grants=b""), 422, "invalid_input",
     ["upload:grants.csv: missing required column(s): id, access, expires"]),
    ("not UTF-8", dict(staff=b"id,status,role\nE001,act\xffive,IT\n"), 422, "invalid_encoding", []),
    ("field over csv limit", dict(grants=b'id,access,expires\nE001,"' + b"a" * 140_000 + b'",\n'),
     422, "invalid_csv", []),
    ("too large", dict(grants=b"id,access,expires\n" + b"E001,read,\n" * 120_000), 413,
     "file_too_large", []),
    ("bad date format", dict(as_of="10/12/2026"), 422, "invalid_as_of", []),
    ("impossible date", dict(as_of="2026-02-30"), 422, "invalid_as_of", []),
]


@pytest.mark.parametrize("_name,kwargs,status,code,problems", INVALID_UPLOADS,
                         ids=[c[0] for c in INVALID_UPLOADS])
def test_invalid_upload_saves_nothing(client, db, _name, kwargs, status, code, problems):
    # First against a new path: no database may be created.
    body = error(upload(client, **kwargs), status, code)
    assert body["problems"] == problems
    assert "Nothing saved" in body["message"] or "nothing saved" in body["message"]
    assert not db.exists()
    # Then against an existing database: it must be byte-for-byte unchanged.
    import_sample(client)
    before = file_state(db)
    error(upload(client, **kwargs), status, code)
    assert file_state(db) == before


def test_invalid_dataset_import_shows_problems_and_saves_nothing(client, db):
    body = error(client.post("/api/datasets/invalid/import", json={"as_of": ASOF}),
                 422, "invalid_input")
    assert len(body["problems"]) == 4
    assert body["problems"][0].startswith("data/examples/bad_staff.csv record 3")
    assert not db.exists()


def test_missing_upload_field_is_a_readable_error(client):
    r = client.post("/api/runs", data={"as_of": ASOF},
                    files={"staff_file": ("staff.csv", STAFF_CSV, "text/csv")})
    body = error(r, 422, "invalid_request")
    assert body["problems"] == ["grants_file: Field required"]


# --- findings ---------------------------------------------------------------------

def test_findings_filter_by_run_status_and_decision(client):
    import_sample(client)
    import_sample(client)
    assert client.post("/api/findings/1/decisions", json=GOOD).status_code == 201
    assert client.post("/api/findings/6/decisions", json=dict(
        GOOD, account="E003", decision="Accept exception",
        rationale="Fictional manager response (demo): contractor offboarding pending.")).status_code == 201

    def ids(**params):
        return [f["id"] for f in client.get("/api/findings", params=params).json()["items"]]

    assert ids() == list(range(1, 9))
    assert ids(run_id=2) == [5, 6, 7, 8]
    assert ids(status="decided") == [1, 6]
    assert ids(status="undecided") == [2, 3, 4, 5, 7, 8]
    assert ids(run_id=1, status="undecided") == [2, 3, 4]
    assert ids(decision="Escalate") == [1]
    assert ids(decision="Accept exception", run_id=1) == []
    assert ids(run_id=99) == []
    page = client.get("/api/findings", params={"limit": 3, "offset": 3}).json()
    assert (page["total"], [f["id"] for f in page["items"]]) == (8, [4, 5, 6])
    for bad in ({"status": "open"}, {"decision": "escalate"}, {"limit": 0}, {"limit": 501},
                {"offset": -1}, {"run_id": "x"}):
        error(client.get("/api/findings", params=bad), 422, "invalid_request")


def test_finding_detail_preserves_original_evidence(client):
    client.post("/api/datasets/messy/import", json={"as_of": ASOF})
    items = client.get("/api/findings").json()["items"]
    # " E001 " with role "it" is a valid IT admin after normalising: no finding.
    assert [f["account"] for f in items] == ["E002", "E003"]
    detail = client.get(f"/api/findings/{items[0]['id']}").json()
    # Original, unnormalised values exactly as in data/examples/messy_*.csv.
    assert detail["evidence"]["grant"] == {"id": "E002", "access": "Admin", "expires": " 2026-12-10"}
    assert detail["evidence"]["owner"] == {"id": "E002", "status": "  ACTIVE ", "role": "Marketing"}
    assert detail["reasons"] == ["Admin outside approved IT role"]
    # Staff has "e003", and IDs are case-sensitive, so E003 is an unknown owner.
    assert client.get(f"/api/findings/{items[1]['id']}").json()["evidence"]["owner"] is None


def test_short_grant_row_is_refused_like_the_cli(client, db, tmp_path):
    short = b"id,access,expires\nE001,admin,\nX100\n"
    body = error(upload(client, grants=short), 422, "invalid_input")
    assert body["problems"] == [f"upload:grants.csv {MISSING.format(n=3, f=f)}"
                                for f in ("access", "expires")]
    assert not db.exists()
    # The CLI reports the same problems for the same bytes, labelled with its path.
    path = tmp_path / "grants.csv"
    path.write_bytes(short)
    r = cli(tmp_path / "cli.db", "import", "data/staff.csv", path, "--as-of", ASOF)
    assert r.returncode == 2
    assert [line.strip().replace(str(path), "upload:grants.csv")
            for line in r.stderr.splitlines()[1:]] == body["problems"]


def test_short_staff_row_is_refused_and_existing_database_unchanged(client, db):
    import_sample(client)
    before = file_state(db)
    body = error(upload(client, staff=b"id,status,role\nE001,active\n"), 422, "invalid_input")
    assert body["problems"] == [f"upload:staff.csv {MISSING.format(n=2, f='role')}"]
    assert file_state(db) == before


def test_stored_short_grant_row_from_older_imports_still_displays(client, db):
    save_short_row_run(db)
    [f] = client.get("/api/findings").json()["items"]
    assert (f["account"], f["access"], f["reasons"]) == ("X100", "", ["Unknown owner"])
    detail = client.get(f"/api/findings/{f['id']}").json()
    assert detail["evidence"]["grant"] == {"id": "X100", "access": None, "expires": None}


# --- decisions --------------------------------------------------------------------

def test_wrong_account_is_refused_and_history_stays_empty(client, db):
    import_sample(client)
    before = file_state(db)
    body = error(client.post("/api/findings/1/decisions", json=GOOD | {"account": "E003"}),
                 409, "account_mismatch")
    assert body["message"] == ("Account mismatch: finding 1 is for account 'E002', not 'E003'. "
                               "No decision recorded. Check the finding before deciding.")
    assert file_state(db) == before
    assert client.get("/api/findings/1/decisions").json() == {
        "finding_id": 1, "account": "E002", "decisions": []}


def test_decision_is_recorded_with_self_reported_reviewer_and_utc_time(client):
    import_sample(client)
    r = client.post("/api/findings/1/decisions", json=GOOD | {"account": "  E002 ", "decision": "escalate"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert (body["finding_id"], body["account"], body["history_length"]) == (1, "E002", 1)
    d = body["decision"]
    assert (d["sequence"], d["decision"], d["reviewer_self_reported"], d["reviewer_verified"]) == (
        1, "Escalate", "Reviewer (demo)", False)
    assert UTC.fullmatch(d["decided_at_utc"])
    assert "does not change access" in body["notice"]
    detail = client.get("/api/findings/1").json()
    assert detail["latest_decision"] == "Escalate"
    assert detail["evidence"]["grant"] == {"id": "E002", "access": "admin", "expires": ""}


def test_history_is_append_only_and_oldest_first(client):
    import_sample(client)
    for decision in ("Escalate", "Recommend revocation", "Accept exception"):
        assert client.post("/api/findings/1/decisions", json=GOOD | {"decision": decision}).status_code == 201
    history = client.get("/api/findings/1/decisions").json()["decisions"]
    assert [(h["sequence"], h["decision"]) for h in history] == [
        (1, "Escalate"), (2, "Recommend revocation"), (3, "Accept exception")]
    [f] = [f for f in client.get("/api/findings").json()["items"] if f["id"] == 1]
    assert (f["latest_decision"], f["decision_count"]) == ("Accept exception", 3)


REJECTED_DECISIONS = [
    ("unknown decision", dict(GOOD, decision="Approve"), 422, "invalid_decision"),
    ("blank account", dict(GOOD, account="  "), 422, "invalid_decision"),
    ("blank reviewer", dict(GOOD, reviewer=" "), 422, "invalid_decision"),
    ("blank rationale", dict(GOOD, rationale=""), 422, "invalid_decision"),
    ("missing field", {k: v for k, v in GOOD.items() if k != "rationale"}, 422, "invalid_request"),
    ("extra field", dict(GOOD, decided_at_utc="2020-01-01T00:00:00Z"), 422, "invalid_request"),
    ("rationale too long", dict(GOOD, rationale="x" * 2001), 422, "invalid_request"),
    ("not a string", dict(GOOD, reviewer=42), 422, "invalid_request"),
]


@pytest.mark.parametrize("_name,payload,status,code", REJECTED_DECISIONS,
                         ids=[c[0] for c in REJECTED_DECISIONS])
def test_rejected_decisions_leave_the_database_unchanged(client, db, _name, payload, status, code):
    import_sample(client)
    before = file_state(db)
    body = error(client.post("/api/findings/1/decisions", json=payload), status, code)
    if code == "invalid_decision":
        assert body["message"].endswith("No decision recorded.")
    assert file_state(db) == before


def test_decision_on_unknown_finding_leaves_database_unchanged(client, db):
    import_sample(client)
    before = file_state(db)
    error(client.post("/api/findings/99/decisions", json=GOOD), 404, "finding_not_found")
    assert file_state(db) == before


def test_timestamp_cannot_be_supplied_by_the_client(client):
    import_sample(client)
    error(client.post("/api/findings/1/decisions", json=GOOD | {"decided_at_utc": "x"}),
          422, "invalid_request")


# --- integrity --------------------------------------------------------------------

def test_api_exposes_no_update_or_delete_and_no_access_changes(client):
    routes = {(m, r.path) for r in client.app.routes if r.path.startswith("/api")
              for m in getattr(r, "methods", ())}
    writes = {(m, p) for m, p in routes if m not in ("GET", "HEAD")}
    assert writes == {("POST", "/api/runs"), ("POST", "/api/datasets/{name}/import"),
                      ("POST", "/api/findings/{finding_id}/decisions")}
    import_sample(client)
    assert client.put("/api/findings/1", json={}).status_code == 405
    assert client.delete("/api/findings/1/decisions").status_code == 405
    assert (ROOT / "data/grants.csv").read_bytes() == GRANTS_CSV  # source data untouched


@pytest.mark.parametrize("sql,message", EDITS)
def test_api_imports_install_the_evidence_triggers(client, db, sql, message):
    import_sample(client)
    assert client.post("/api/findings/1/decisions", json=GOOD).status_code == 201
    assert triggers(db) == ALL_TRIGGERS
    conn = sqlite3.connect(db)
    with pytest.raises(sqlite3.IntegrityError, match=message):
        conn.execute(sql)
    conn.close()


def test_api_reads_do_not_upgrade_a_legacy_database(client, db):
    make_pre_change_db(db)
    before = file_state(db)
    assert client.get("/api/summary").json()["decisions_recorded"] == 2
    history = client.get("/api/findings/1/decisions").json()["decisions"]
    assert [h["decision"] for h in history] == ["Escalate", "Recommend revocation"]
    assert client.get("/api/findings", params={"decision": "Recommend revocation"}).json()["total"] == 1
    assert file_state(db) == before
    assert triggers(db) == LEGACY_TRIGGERS


def test_api_decision_upgrades_a_legacy_database_and_keeps_rows(client, db):
    make_pre_change_db(db)
    old = snapshot(db)
    assert client.post("/api/findings/1/decisions", json=GOOD).status_code == 201
    assert triggers(db) == ALL_TRIGGERS
    new = snapshot(db)
    assert new["runs"] == old["runs"] and new["findings"] == old["findings"]
    assert new["decisions"][:2] == old["decisions"]
    assert len(new["decisions"]) == 3


def test_rejected_decision_does_not_upgrade_a_legacy_database(client, db):
    make_pre_change_db(db)
    before = file_state(db)
    error(client.post("/api/findings/1/decisions", json=GOOD | {"account": "E003"}),
          409, "account_mismatch")
    assert file_state(db) == before
    assert triggers(db) == LEGACY_TRIGGERS


def test_read_only_database_refuses_writes_but_still_reads(client, db, make_readonly):
    import_sample(client)
    make_readonly(db)
    before = file_state(db)
    assert client.get("/api/summary").json()["findings"] == 4
    error(client.post("/api/findings/1/decisions", json=GOOD), 503, "database_read_only")
    error(client.post("/api/datasets/sample/import", json={"as_of": ASOF}), 503, "database_read_only")
    assert file_state(db) == before


def test_non_sqlite_file_is_a_clear_error_and_is_not_changed(client, db):
    db.write_bytes(STAFF_CSV)
    for r in (client.get("/api/summary"), client.post("/api/findings/1/decisions", json=GOOD),
              client.post("/api/datasets/sample/import", json={"as_of": ASOF})):
        body = error(r, 500, "database_error")
        assert "file is not a database" in body["message"]
    assert db.read_bytes() == STAFF_CSV


def test_api_refuses_the_cli_database(monkeypatch):
    with pytest.raises(RuntimeError, match="separate demonstration database"):
        api.create_app(ROOT / "iaagp.db")
    monkeypatch.setenv("IAAGP_DB", str(ROOT / "iaagp.db"))
    with pytest.raises(RuntimeError):
        api.create_app()


def test_database_path_comes_from_the_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("IAAGP_DB", str(tmp_path / "env.db"))
    app = api.create_app()
    assert app.state.db == (tmp_path / "env.db").resolve()
    monkeypatch.delenv("IAAGP_DB")
    assert api.create_app().state.db == (ROOT / "iaagp-demo.db").resolve()


# --- CLI and API agree ------------------------------------------------------------

def stored(db):
    conn = sqlite3.connect(db)
    rows = (conn.execute("SELECT review_date, staff_file, grants_file, grants_reviewed FROM runs").fetchall(),
            conn.execute("SELECT run_id, record, grant_json, owner_json, reasons_json FROM findings").fetchall())
    conn.close()
    return rows


def test_cli_and_api_imports_store_identical_runs(tmp_path):
    cli_db, api_db = tmp_path / "cli.db", tmp_path / "api.db"
    r = cli(cli_db, "import", "data/staff.csv", "data/grants.csv", "--as-of", ASOF)
    assert r.returncode == 0, r.stderr
    import_sample(TestClient(api.create_app(api_db)))
    assert stored(cli_db) == stored(api_db)


def test_cli_and_api_show_the_same_findings_and_decisions(client, db):
    assert cli(db, "import", "data/staff.csv", "data/grants.csv", "--as-of", ASOF).returncode == 0
    # A decision recorded through the CLI appears in the API ...
    assert cli(db, "decide", 1, "--account", "E002", "--decision", "Escalate",
               "--reviewer", "Reviewer (demo)", "--rationale", WHY_ESCALATE).returncode == 0
    # ... and one recorded through the API appears in the CLI.
    assert client.post("/api/findings/4/decisions", json=dict(
        GOOD, account="E999", decision="Recommend revocation",
        rationale="Grant E999 has no matching staff record.")).status_code == 201

    listed = cli(db, "list").stdout.splitlines()[1:]
    items = client.get("/api/findings").json()["items"]
    assert len(listed) == len(items) == 4
    for line, f in zip(listed, items):
        assert line.split()[:5] == [str(f["id"]), str(f["run_id"]), str(f["record"]),
                                    f["account"], f["access"]]
        assert "; ".join(f["reasons"]) in line
        assert line.rstrip().endswith(f["latest_decision"] or "(none)")

    shown = cli(db, "show", 4).stdout
    detail = client.get("/api/findings/4").json()
    assert f"grant: {json.dumps(detail['evidence']['grant'])}" in shown
    assert f"owner: {json.dumps(detail['evidence']['owner'])}" in shown
    for d in detail["decisions"]:
        assert f"{d['decided_at_utc']}  {d['decision']}" in shown
        assert f"Reviewer (self-reported): {d['reviewer_self_reported']}" in shown
    assert client.get("/api/findings/1").json()["decisions"][0]["rationale"] == WHY_ESCALATE


def test_cli_refuses_the_same_wrong_account_as_the_api(client, db):
    import_sample(client)
    before = file_state(db)
    r = cli(db, "decide", 1, "--account", "E003", "--decision", "Escalate",
            "--reviewer", "Reviewer (demo)", "--rationale", WHY_ESCALATE)
    assert r.returncode == 1 and "finding 1 is for account 'E002', not 'E003'" in r.stderr
    error(client.post("/api/findings/1/decisions", json=GOOD | {"account": "E003"}),
          409, "account_mismatch")
    assert file_state(db) == before


# --- stable reason codes (Phase 2.5) ------------------------------------------------

CODES = {"Unknown owner": "unknown_owner", "Owner not confirmed active": "owner_not_active",
         "Admin outside approved IT role": "admin_outside_it", "Expired grant": "expired_grant"}


def test_findings_carry_reason_codes_beside_descriptions(client):
    import_sample(client)
    for f in client.get("/api/findings").json()["items"]:
        assert f["reason_codes"] == [CODES[d] for d in f["reasons"]]
        detail = client.get(f"/api/findings/{f['id']}").json()
        assert (detail["reasons"], detail["reason_codes"]) == (f["reasons"], f["reason_codes"])
    s = client.get("/api/summary").json()
    assert s["findings_by_reason_code"] == {
        "unknown_owner": 1, "owner_not_active": 1, "admin_outside_it": 1, "expired_grant": 1}
    assert client.get("/api/runs/1").json()["findings_by_reason_code"] == s["findings_by_reason_code"]


def test_meta_lists_reason_codes_decisions_and_page_size(client):
    meta = client.get("/api/meta").json()
    assert meta["finding_reasons"] == [{"code": c, "description": d} for d, c in CODES.items()]
    assert meta["decisions"] == ["Recommend revocation", "Accept exception", "Escalate"]
    assert meta["finding_statuses"] == ["undecided", "decided"]
    assert meta["max_page_size"] == 500
    assert "Self-reported" in meta["reviewer_identity"]


def test_filter_by_reason_code(client):
    staff = b"id,status,role\nE010,left,Sales\nE011,active,IT\n"
    grants = b"id,access,expires\nE010,admin,2026-01-01\nE011,read,2026-01-01\nE012,read,\n"
    assert upload(client, staff, grants).status_code == 201

    def accounts(**params):
        return [f["account"] for f in client.get("/api/findings", params=params).json()["items"]]

    assert accounts(reason="expired_grant") == ["E010", "E011"]  # E010 has three reasons
    assert accounts(reason="admin_outside_it") == ["E010"]
    assert accounts(reason="unknown_owner") == ["E012"]
    assert accounts(reason="expired_grant", status="undecided") == ["E010", "E011"]
    body = error(client.get("/api/findings", params={"reason": "Expired grant"}), 422, "invalid_request")
    assert body["problems"][0].startswith("query.reason: Input should be 'unknown_owner'")


def test_legacy_database_gets_reason_codes_without_changes(client, db):
    make_pre_change_db(db)
    before = file_state(db)
    items = client.get("/api/findings").json()["items"]
    assert [f["reason_codes"] for f in items] == [
        ["admin_outside_it"], ["owner_not_active"], ["expired_grant"], ["unknown_owner"]]
    assert client.get("/api/findings", params={"reason": "expired_grant"}).json()["total"] == 1
    assert file_state(db) == before


def test_cli_output_is_unchanged_by_reason_codes(client, db):
    import_sample(client)
    listed = cli(db, "list").stdout
    assert "Admin outside approved IT role" in listed and "admin_outside_it" not in listed
    shown = cli(db, "show", 1).stdout
    assert "  - Admin outside approved IT role" in shown.splitlines()


# --- database files and unexpected errors (Phase 2.5) -------------------------------

def test_non_sqlite_file_message_names_the_setting(client, db):
    db.write_bytes(STAFF_CSV)
    body = error(client.get("/api/summary"), 500, "database_error")
    assert body["message"] == (
        "api.db is not a usable IAAGP database (SQLite says: file is not a database). "
        "Check the IAAGP_DB setting: it should be a file created by an import. Nothing was changed.")


def test_unexpected_errors_use_the_error_shape(db, monkeypatch):
    def boom(*_args, **_kwargs):
        raise RuntimeError("secret detail")
    monkeypatch.setattr(api.queries, "summary", boom)
    client = TestClient(api.create_app(db), raise_server_exceptions=False)
    body = error(client.get("/api/summary"), 500, "internal_error")
    assert "secret" not in body["message"]


# --- OpenAPI contract for the frontend (Phase 2.5) ----------------------------------

def test_committed_openapi_schema_is_current():
    from iaagp_api import openapi
    assert openapi.OUTPUT.read_text(encoding="utf-8") == openapi.render(), (
        "docs/openapi.json is out of date: run python -m iaagp_api.openapi")
    assert not (ROOT / "openapi-export.db").exists()


def test_operation_ids_are_the_handler_names(client):
    spec = client.get("/openapi.json").json()
    ids = {(m.upper(), p): op["operationId"] for p, ops in spec["paths"].items() for m, op in ops.items()}
    assert ids == {
        ("GET", "/api/health"): "health", ("GET", "/api/meta"): "meta",
        ("GET", "/api/summary"): "summary", ("GET", "/api/runs"): "list_runs",
        ("POST", "/api/runs"): "import_upload", ("GET", "/api/runs/{run_id}"): "get_run",
        ("GET", "/api/datasets"): "list_datasets",
        ("POST", "/api/datasets/{name}/import"): "import_dataset",
        ("GET", "/api/findings"): "list_findings",
        ("GET", "/api/findings/{finding_id}"): "show_finding",
        ("GET", "/api/findings/{finding_id}/decisions"): "decision_history",
        ("POST", "/api/findings/{finding_id}/decisions"): "decide"}


def test_schema_documents_reason_codes_and_every_error_code(client):
    spec = client.get("/openapi.json").json()
    schemas = spec["components"]["schemas"]
    assert schemas["Reason"]["properties"]["code"]["enum"] == list(CODES.values())
    assert set(schemas["ReasonCounts"]["required"]) == set(CODES.values())
    documented = set(schemas["ErrorDetail"]["properties"]["code"]["enum"])
    source = (ROOT / "iaagp_api/main.py").read_text()
    used = set(re.findall(r"(?:ApiError|_error)\(\s*\d+,\s*'(\w+)'", source))
    used |= {"not_found", "http_error"}  # chosen by status in the HTTP error handler
    assert used <= documented, used - documented
    assert "HTTPValidationError" not in schemas  # 422s use the shared error shape


# --- long account identifiers (pre-integration fix) -----------------------------------

LONG_IDS = ["L" * 65, "X-" + "9" * 4998]  # just over the old 64 cap, and far over it


@pytest.mark.parametrize("account", LONG_IDS, ids=["65 chars", "5000 chars"])
def test_long_imported_account_can_be_reviewed_through_the_api(client, db, account):
    grants = f"id,access,expires\n {account} ,read,\n".encode()
    assert upload(client, grants=grants).status_code == 201
    [f] = client.get("/api/findings").json()["items"]
    assert f["account"] == account  # trimmed for display, never shortened
    r = client.post(f"/api/findings/{f['id']}/decisions", json=GOOD | {"account": account})
    assert r.status_code == 201, r.text
    assert r.json()["account"] == account
    detail = client.get(f"/api/findings/{f['id']}").json()
    assert detail["evidence"]["grant"]["id"] == f" {account} "  # original value, unchanged
    assert [d["decision"] for d in detail["decisions"]] == ["Escalate"]


def test_long_account_must_still_match_exactly(client, db):
    account = LONG_IDS[1]
    assert upload(client, grants=f"id,access,expires\n{account},read,\n".encode()).status_code == 201
    before = file_state(db)
    for wrong in (account[:-1], account + "0", account[:64], account.lower(), "Z" * 200_000):
        body = error(client.post("/api/findings/1/decisions", json=GOOD | {"account": wrong}),
                     409, "account_mismatch")
        assert body["message"].startswith("Account mismatch: finding 1 is for account")
    assert file_state(db) == before
    assert client.get("/api/findings/1/decisions").json()["decisions"] == []


def test_cli_and_api_agree_on_long_accounts(client, db, tmp_path):
    account = LONG_IDS[0]
    grants = tmp_path / "grants.csv"
    grants.write_text(f"id,access,expires\n{account},admin,\n")
    assert cli(db, "import", "data/staff.csv", grants, "--as-of", ASOF).returncode == 0
    r = cli(db, "decide", 1, "--account", account, "--decision", "Escalate",
            "--reviewer", "Reviewer (demo)", "--rationale", "Fictional: long ID via CLI.")
    assert r.returncode == 0, r.stderr
    assert client.post("/api/findings/1/decisions", json=GOOD | {
        "account": account, "decision": "Recommend revocation"}).status_code == 201
    assert f'"id": "{account}"' in cli(db, "show", 1).stdout
    history = client.get("/api/findings/1/decisions").json()
    assert history["account"] == account
    assert [d["decision"] for d in history["decisions"]] == ["Escalate", "Recommend revocation"]


def test_decision_schema_has_no_account_length_cap(client):
    account = client.get("/openapi.json").json()["components"]["schemas"]["DecisionIn"]["properties"]["account"]
    assert "maxLength" not in account


# --- documentation matches the contract ------------------------------------------

def documented_models():
    text = (ROOT / "docs/API.md").read_text(encoding="utf-8")
    section = text[text.index("## 4. Response models"):text.index("## 5.")]
    rows = re.findall(r"^\| `(\w+)`(?: \(list item\))? \| (.+?) \| .*\|$", section, re.M)
    return {model: re.findall(r"`(\w+)`", fields) for model, fields in rows}


def test_docs_list_every_response_field(client):
    schemas = client.get("/openapi.json").json()["components"]["schemas"]
    documented = documented_models()
    for model, fields in documented.items():
        assert fields == list(schemas[model]["properties"]), model
    # Request bodies, the error envelope (section 9) and small nested types
    # (described in the Notes column) are documented elsewhere.
    elsewhere = {"DecisionIn", "DatasetImportIn", "Body_import_upload", "ErrorResponse",
                 "ErrorDetail", "Evidence", "Reason", "ReasonCounts"}
    assert set(documented) == set(schemas) - elsewhere


def test_finding_detail_has_no_decision_count_and_history_gives_it(client):
    import_sample(client)
    for _ in range(2):
        assert client.post("/api/findings/1/decisions", json=GOOD).status_code == 201
    detail = client.get("/api/findings/1").json()
    assert "decision_count" not in detail
    [listed] = [f for f in client.get("/api/findings").json()["items"] if f["id"] == 1]
    assert listed["decision_count"] == len(detail["decisions"]) == 2
