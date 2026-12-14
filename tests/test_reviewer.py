import json
import os
import re
import sqlite3
import stat
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import reviewer  # noqa: E402
from review import InputError  # noqa: E402
from reviewer import (  # noqa: E402
    AccountMismatch, connect, get_finding, import_run, list_findings, record_decision,
)

ASOF = date(2026, 12, 10)
STAFF, GRANTS = ROOT / "data/staff.csv", ROOT / "data/grants.csv"
BAD_STAFF, BAD_GRANTS = ROOT / "data/examples/bad_staff.csv", ROOT / "data/examples/bad_grants.csv"

# Rationales use only what the stored evidence shows. Manager replies are fictional.
WHY_ESCALATE = "Grant E002 is admin; staff record shows role Marketing, outside the approved IT role."
WHY_REVOKE = "Fictional manager response (demo): admin is not needed for Marketing duties."


@pytest.fixture
def db(tmp_path):
    return tmp_path / "test.db"


def finding_for(conn, account):
    """Look the finding up by account, as a reviewer would with list/show,
    instead of assuming a finding number."""
    [row] = [r for r in list_findings(conn) if f'"id": "{account}"' in r["grant_json"]]
    return row["id"]


def counts(conn):
    return [conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            for t in ("runs", "findings", "decisions")]


def cli(db, *args):
    return subprocess.run(
        [sys.executable, str(ROOT / "reviewer.py"), "--db", str(db), *map(str, args)],
        capture_output=True, text=True,
    )


# --- import --------------------------------------------------------------

def test_import_saves_review_date_findings_and_evidence(db):
    conn = connect(db)
    run_id = import_run(conn, STAFF, GRANTS, ASOF)
    assert len(list_findings(conn, run_id)) == 4  # E001's clean admin grant is not a finding
    f = get_finding(conn, finding_for(conn, "E002"))
    assert f["review_date"] == "2026-12-10"
    assert f["record"] == 3
    assert f["reasons"] == ["Admin outside approved IT role"]
    assert f["grant"] == {"id": "E002", "access": "admin", "expires": ""}
    assert f["owner"] == {"id": "E002", "status": "active", "role": "Marketing"}
    assert f["decisions"] == []


def test_invalid_import_leaves_no_partial_run(db):
    conn = connect(db)
    import_run(conn, STAFF, GRANTS, ASOF)
    before = counts(conn)
    with pytest.raises(InputError):
        import_run(conn, BAD_STAFF, BAD_GRANTS, ASOF)
    assert counts(conn) == before == [1, 4, 0]


def test_cli_invalid_import_exits_2_and_creates_no_database(db):
    proc = cli(db, "import", BAD_STAFF, BAD_GRANTS, "--as-of", "2026-12-10")
    assert proc.returncode == 2
    assert proc.stdout == ""
    assert proc.stderr.startswith("Input error - nothing saved:")
    assert not db.exists()


def test_cli_invalid_import_leaves_existing_database_unchanged(db):
    assert cli(db, "import", STAFF, GRANTS, "--as-of", "2026-12-10").returncode == 0
    before = db.read_bytes()
    proc = cli(db, "import", BAD_STAFF, BAD_GRANTS, "--as-of", "2026-12-10")
    assert proc.returncode == 2
    assert db.read_bytes() == before


# --- missing files ---------------------------------------------------------

@pytest.mark.parametrize("which", ["staff", "grants"])
def test_cli_missing_csv_is_a_clear_error_and_creates_no_database(db, tmp_path, which):
    missing = tmp_path / f"no_such_{which}.csv"
    staff, grants = (missing, GRANTS) if which == "staff" else (STAFF, missing)
    proc = cli(db, "import", staff, grants, "--as-of", "2026-12-10")
    assert proc.returncode == 1
    assert proc.stdout == ""
    assert "Traceback" not in proc.stderr
    assert proc.stderr.strip() == f"Error: cannot read {missing}: No such file or directory. Nothing saved."
    assert not db.exists()


def test_cli_missing_csv_leaves_existing_database_unchanged(db, tmp_path):
    assert cli(db, "import", STAFF, GRANTS, "--as-of", "2026-12-10").returncode == 0
    before = db.read_bytes()
    proc = cli(db, "import", tmp_path / "no_such_staff.csv", GRANTS, "--as-of", "2026-12-10")
    assert proc.returncode == 1
    assert "Traceback" not in proc.stderr
    assert db.read_bytes() == before


@pytest.mark.parametrize("args", [
    ["list"],
    ["show", "1"],
    ["decide", "1", "--account", "E002", "--decision", "Escalate",
     "--reviewer", "R", "--rationale", "why"],
])
def test_cli_missing_database_fails_without_creating_it(tmp_path, args):
    missing = tmp_path / "demoo.db"
    proc = cli(missing, *args)
    assert proc.returncode == 1
    assert proc.stdout == ""
    assert proc.stderr.startswith(f"Error: database not found: {missing} (no file was created).")
    assert "--db goes before the subcommand" in proc.stderr
    assert not missing.exists()


# --- display ---------------------------------------------------------------

MISSING = ("record {n}, field '{f}': missing, the record has fewer columns than the header"
           " (give an empty value, e.g. a trailing comma, if there is none)")


def test_cli_refuses_short_grant_row_and_creates_no_database(db, tmp_path):
    # Since Phase 2.5 a record with fewer columns than the header is invalid.
    # An explicitly empty optional field (E001's trailing comma) stays valid.
    short = tmp_path / "short_grants.csv"
    short.write_text("id,access,expires\nE001,admin,\nX100\n")
    imported = cli(db, "import", STAFF, short, "--as-of", "2026-12-10")
    assert imported.returncode == 2
    assert imported.stdout == ""
    assert imported.stderr.splitlines() == [
        "Input error - nothing saved:",
        f"  {short} " + MISSING.format(n=3, f="access"),
        f"  {short} " + MISSING.format(n=3, f="expires")]
    assert not db.exists()


def save_short_row_run(db):
    """A run holding a short grant row, as imports before Phase 2.5 stored it
    (missing fields as null). Such databases must still display."""
    conn = connect(db)
    reviewer.save_run(conn, "staff.csv", "short_grants.csv", ASOF, [
        dict(row=2, grant={"id": "E001", "access": "admin", "expires": ""},
             owner={"id": "E001", "status": "active", "role": "IT"}, review=[]),
        dict(row=3, grant={"id": "X100", "access": None, "expires": None}, owner=None,
             review=["Unknown owner"])])
    conn.close()


def test_cli_list_and_show_handle_stored_short_grant_row(db):
    save_short_row_run(db)
    listed = cli(db, "list")
    assert listed.returncode == 0, listed.stderr
    [row] = listed.stdout.splitlines()[1:]
    assert row.split() == ["1", "1", "3", "X100", "Unknown", "owner", "(none)"]

    shown = cli(db, "show", "1")
    assert shown.returncode == 0, shown.stderr
    assert '  grant: {"id": "X100", "access": null, "expires": null}' in shown.stdout.splitlines()


# --- targeting the right account ------------------------------------------

def test_cli_wrong_account_is_refused_then_right_account_succeeds(db):
    assert cli(db, "import", STAFF, GRANTS, "--as-of", "2026-12-10").returncode == 0
    conn = connect(db)
    e003, e002 = finding_for(conn, "E003"), finding_for(conn, "E002")
    conn.close()

    # The demo mix-up: aiming at E002 but typing E003's finding number.
    wrong = cli(db, "decide", e003, "--account", "E002", "--decision", "Escalate",
                "--reviewer", "Test Reviewer", "--rationale", WHY_ESCALATE)
    assert wrong.returncode == 1
    assert wrong.stdout == ""
    assert wrong.stderr.strip() == (
        f"Error: Account mismatch: finding {e003} is for account 'E003', not 'E002'. "
        f'No decision recorded. Run "list" and "show {e003}" to check the target.'
    )

    right = cli(db, "decide", e002, "--account", "E002", "--decision", "Escalate",
                "--reviewer", "Test Reviewer", "--rationale", WHY_ESCALATE)
    assert right.returncode == 0
    assert right.stdout.strip() == f"Recorded for finding {e002}, account E002: Escalate"

    conn = connect(db)
    assert get_finding(conn, e003)["decisions"] == []
    assert [d["decision"] for d in get_finding(conn, e002)["decisions"]] == ["Escalate"]
    conn.close()


def test_account_is_trimmed_but_case_sensitive(db):
    conn = connect(db)
    import_run(conn, STAFF, GRANTS, ASOF)
    fid = finding_for(conn, "E002")
    with pytest.raises(AccountMismatch):
        record_decision(conn, fid, "e002", "Escalate", "R", WHY_ESCALATE)
    assert record_decision(conn, fid, "  E002 ", "Escalate", "R", WHY_ESCALATE) == ("E002", "Escalate")


def test_account_check_works_for_unknown_owner(db):
    conn = connect(db)
    import_run(conn, STAFF, GRANTS, ASOF)
    fid = finding_for(conn, "E999")
    assert get_finding(conn, fid)["owner"] is None
    assert record_decision(conn, fid, "E999", "Escalate", "R",
                           "Grant E999 has no matching staff record.") == ("E999", "Escalate")


# --- decision history -----------------------------------------------------

def test_history_is_append_only_and_survives_reopening(db):
    conn = connect(db)
    import_run(conn, STAFF, GRANTS, ASOF)
    fid = finding_for(conn, "E002")
    record_decision(conn, fid, "E002", "escalate", "  Test Reviewer ", WHY_ESCALATE)
    record_decision(conn, fid, "E002", "Recommend revocation", "Second Reviewer", WHY_REVOKE)
    conn.close()

    conn = connect(db)
    f = get_finding(conn, fid)
    conn.close()
    assert f["grant"] == {"id": "E002", "access": "admin", "expires": ""}
    assert [(d["decision"], d["reviewer_self_reported"], d["rationale"]) for d in f["decisions"]] == [
        ("Escalate", "Test Reviewer", WHY_ESCALATE),
        ("Recommend revocation", "Second Reviewer", WHY_REVOKE),
    ]


def test_same_second_decisions_keep_insertion_order(db, monkeypatch):
    monkeypatch.setattr(reviewer, "utc_now", lambda: "2026-12-10T12:00:00Z")
    conn = connect(db)
    import_run(conn, STAFF, GRANTS, ASOF)
    fid = finding_for(conn, "E002")
    order = ["Recommend revocation", "Escalate", "Accept exception"]  # not alphabetical
    for decision in order:
        record_decision(conn, fid, "E002", decision, "R", WHY_ESCALATE)
    decisions = get_finding(conn, fid)["decisions"]
    assert {d["decided_at_utc"] for d in decisions} == {"2026-12-10T12:00:00Z"}
    assert [d["decision"] for d in decisions] == order
    [row] = [r for r in list_findings(conn) if r["id"] == fid]
    assert row["latest_decision"] == "Accept exception"


def test_timestamp_is_generated_in_utc(db):
    conn = connect(db)
    import_run(conn, STAFF, GRANTS, ASOF)
    fid = finding_for(conn, "E002")
    before = datetime.now(timezone.utc).replace(microsecond=0)
    record_decision(conn, fid, "E002", "Accept exception", "R", WHY_ESCALATE)
    stamp = get_finding(conn, fid)["decisions"][0]["decided_at_utc"]
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", stamp)
    parsed = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    assert before <= parsed <= datetime.now(timezone.utc)


@pytest.mark.parametrize("account,decision,reviewer_name,rationale,message", [
    ("", "Escalate", "R", "why", "Account ID is required"),
    ("  ", "Escalate", "R", "why", "Account ID is required"),
    ("E002", "Escalate", "", "why", "Reviewer name is required"),
    ("E002", "Escalate", "   ", "why", "Reviewer name is required"),
    ("E002", "Escalate", "R", "", "Rationale is required"),
    ("E002", "Escalate", "R", " \t ", "Rationale is required"),
    ("E002", "Ignore it", "R", "why", "Decision must be one of"),
    ("E003", "Escalate", "R", "why", "Account mismatch"),
])
def test_invalid_decisions_are_rejected_and_not_saved(db, account, decision, reviewer_name,
                                                       rationale, message):
    conn = connect(db)
    import_run(conn, STAFF, GRANTS, ASOF)
    with pytest.raises(ValueError, match=message):
        record_decision(conn, finding_for(conn, "E002"), account, decision, reviewer_name, rationale)
    assert counts(conn)[2] == 0


def test_decision_on_unknown_finding_is_rejected(db):
    conn = connect(db)
    with pytest.raises(LookupError):
        record_decision(conn, 999, "E002", "Escalate", "R", "why")


def test_database_refuses_edits_to_decisions(db):
    conn = connect(db)
    import_run(conn, STAFF, GRANTS, ASOF)
    record_decision(conn, finding_for(conn, "E002"), "E002", "Escalate", "R", WHY_ESCALATE)
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        conn.execute("UPDATE decisions SET rationale = 'changed'")
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        conn.execute("DELETE FROM decisions")


# --- read-only runs and findings, including databases made before the triggers

# The schema exactly as committed in 1527fb5: only decisions had triggers.
PRE_CHANGE_SCHEMA = """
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
-- The application only ever inserts decisions. These triggers stop accidental
-- edits through SQL too, but anyone who can write the file can drop them.
CREATE TRIGGER IF NOT EXISTS decisions_no_update BEFORE UPDATE ON decisions
    BEGIN SELECT RAISE(ABORT, 'decision history is append-only'); END;
CREATE TRIGGER IF NOT EXISTS decisions_no_delete BEFORE DELETE ON decisions
    BEGIN SELECT RAISE(ABORT, 'decision history is append-only'); END;
"""

ALL_TRIGGERS = {f"{table}_no_{op}" for table in ("runs", "findings", "decisions")
                for op in ("update", "delete")}

EDITS = [
    ("UPDATE runs SET review_date = '2020-01-01'", "imported runs are read-only"),
    ("DELETE FROM runs", "imported runs are read-only"),
    ("UPDATE findings SET owner_json = '{}' WHERE id = 1", "imported findings are read-only"),
    ("DELETE FROM findings WHERE id = 2", "imported findings are read-only"),  # E003, no decisions
    ("UPDATE decisions SET rationale = 'changed'", "decision history is append-only"),
    ("DELETE FROM decisions", "decision history is append-only"),
]

LEGACY_TRIGGERS = {"decisions_no_update", "decisions_no_delete"}


def make_pre_change_db(path):
    """A database as the 1527fb5 code left it: one run, four findings, two
    decisions on E002 (in the same second), and triggers on decisions only.
    Written with plain SQL so none of the code under test, which now installs
    triggers, runs here."""
    results = reviewer.review_files(STAFF, GRANTS, ASOF)
    conn = sqlite3.connect(path)
    conn.executescript(PRE_CHANGE_SCHEMA)
    with conn:
        conn.execute(
            "INSERT INTO runs (review_date, staff_file, grants_file, grants_reviewed, imported_at_utc)"
            " VALUES ('2026-12-10', 'staff.csv', 'grants.csv', ?, '2026-12-10T09:00:00Z')",
            (len(results),))
        conn.executemany(
            "INSERT INTO findings (run_id, record, grant_json, owner_json, reasons_json)"
            " VALUES (1, ?, ?, ?, ?)",
            [(r["row"], json.dumps(r["grant"]),
              None if r["owner"] is None else json.dumps(r["owner"]), json.dumps(r["review"]))
             for r in results if r["review"]])
        conn.executemany(
            "INSERT INTO decisions (finding_id, decision, reviewer_self_reported, rationale, decided_at_utc)"
            " VALUES (1, ?, 'Reviewer (demo)', ?, '2026-12-10T10:00:00Z')",
            [("Escalate", WHY_ESCALATE), ("Recommend revocation", WHY_REVOKE)])
    conn.close()


def make_upgraded_db(path):
    """A database written by the current code: import plus two decisions on E002."""
    assert cli(path, "import", STAFF, GRANTS, "--as-of", "2026-12-10").returncode == 0
    for decision, why in (("Escalate", WHY_ESCALATE), ("Recommend revocation", WHY_REVOKE)):
        assert cli(path, "decide", 1, "--account", "E002", "--decision", decision,
                   "--reviewer", "Reviewer (demo)", "--rationale", why).returncode == 0


def ro(path):
    """Open with SQLite mode=ro, so the test helpers themselves never write."""
    return sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)


def snapshot(path):
    """Every row of every table, plus the AUTOINCREMENT counter."""
    conn = ro(path)
    rows = {t: conn.execute(f"SELECT * FROM {t} ORDER BY rowid").fetchall()
            for t in ("runs", "findings", "decisions", "sqlite_sequence")}
    conn.close()
    return rows


def triggers(path):
    conn = ro(path)
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'")}
    conn.close()
    return names


def file_state(path):
    return Path(path).read_bytes(), os.stat(path).st_mtime_ns


@pytest.fixture
def make_readonly():
    """Make a file genuinely read-only, then restore it so the temp directory can
    be removed. On Windows os.chmod sets the read-only attribute, which stops
    writes through normal APIs even for administrators. On POSIX, root ignores
    permission bits, so the test is skipped if opening for write still works."""
    changed = []

    def _make(path):
        os.chmod(path, stat.S_IREAD)
        changed.append(path)
        try:
            with open(path, "r+b"):
                pass
        except PermissionError:
            return
        pytest.skip("cannot make a file read-only here (running as root?)")

    yield _make
    for path in changed:
        os.chmod(path, stat.S_IREAD | stat.S_IWRITE)


def assert_list_and_show_read(db):
    listed = cli(db, "list")
    assert listed.returncode == 0, listed.stderr
    lines = listed.stdout.splitlines()
    assert len(lines) == 5
    assert lines[1].split()[:4] == ["1", "1", "3", "E002"]
    assert lines[1].endswith("Recommend revocation")
    shown = cli(db, "show", 1)
    assert shown.returncode == 0, shown.stderr
    assert "Decision history (2, oldest first):" in shown.stdout
    assert shown.stdout.index("Escalate") < shown.stdout.index("Recommend revocation")


# --- list and show never write ------------------------------------------------

@pytest.mark.parametrize("schema", ["1527fb5", "upgraded"])
@pytest.mark.parametrize("read_only_file", [False, True], ids=["writable-file", "read-only-file"])
def test_list_and_show_leave_database_byte_for_byte_unchanged(db, make_readonly, schema, read_only_file):
    (make_pre_change_db if schema == "1527fb5" else make_upgraded_db)(db)
    expected = LEGACY_TRIGGERS if schema == "1527fb5" else ALL_TRIGGERS
    assert triggers(db) == expected
    if read_only_file:
        make_readonly(db)
    before = file_state(db)

    assert_list_and_show_read(db)

    assert file_state(db) == before  # same bytes and modification time
    assert triggers(db) == expected  # no upgrade on read
    assert sorted(p.name for p in db.parent.iterdir()) == [db.name]  # no journal or new file


# --- the next valid write installs all six triggers ---------------------------

def test_next_valid_decide_installs_all_triggers_and_keeps_history(db):
    make_pre_change_db(db)
    before = snapshot(db)

    proc = cli(db, "decide", 1, "--account", "E002", "--decision", "Accept exception",
               "--reviewer", "Reviewer (demo)", "--rationale", "Fictional exception approved for the demo.")
    assert proc.returncode == 0, proc.stderr

    assert triggers(db) == ALL_TRIGGERS
    after = snapshot(db)
    assert after["runs"] == before["runs"]
    assert after["findings"] == before["findings"]
    assert after["decisions"][:2] == before["decisions"]  # same IDs and rows
    assert [d[0] for d in after["decisions"]] == [1, 2, 3]
    shown = cli(db, "show", 1).stdout
    positions = [shown.index(d) for d in ("Escalate", "Recommend revocation", "Accept exception")]
    assert positions == sorted(positions)  # legacy same-second pair, then the new one


def test_next_valid_import_installs_all_triggers_and_keeps_rows(db):
    make_pre_change_db(db)
    before = snapshot(db)

    proc = cli(db, "import", STAFF, GRANTS, "--as-of", "2026-12-11")
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "Saved run 2 (review date 2026-12-11): 5 grants reviewed, 4 findings."

    assert triggers(db) == ALL_TRIGGERS
    after = snapshot(db)
    for table in ("runs", "findings"):
        assert after[table][:len(before[table])] == before[table]
    assert [f[0] for f in after["findings"]] == [1, 2, 3, 4, 5, 6, 7, 8]
    assert after["decisions"] == before["decisions"]


@pytest.mark.parametrize("schema", ["new", "1527fb5"])
@pytest.mark.parametrize("sql,message", EDITS)
def test_sql_edits_are_refused_after_any_write(db, schema, sql, message):
    if schema == "new":
        make_upgraded_db(db)
    else:
        make_pre_change_db(db)
        assert cli(db, "decide", 1, "--account", "E002", "--decision", "Escalate",
                   "--reviewer", "R", "--rationale", WHY_ESCALATE).returncode == 0
    before = snapshot(db)
    conn = sqlite3.connect(db)
    conn.execute("PRAGMA foreign_keys = ON")
    with pytest.raises(sqlite3.DatabaseError, match=message):
        with conn:
            conn.execute(sql)
    conn.close()
    assert snapshot(db) == before


# --- rejected or failed writes change nothing ---------------------------------

@pytest.mark.parametrize("args,message", [
    (["decide", 2, "--account", "E002", "--rationale", WHY_ESCALATE], "Account mismatch"),
    (["decide", 99, "--account", "E002", "--rationale", WHY_ESCALATE], "No finding with ID 99"),
    (["decide", 1, "--account", "E002", "--rationale", " "], "Rationale is required"),
])
def test_rejected_decision_leaves_legacy_database_unchanged(db, args, message):
    make_pre_change_db(db)
    before = file_state(db)[0]
    proc = cli(db, *args, "--decision", "Escalate", "--reviewer", "Reviewer (demo)")
    assert proc.returncode == 1
    assert message in proc.stderr
    assert "Traceback" not in proc.stderr
    assert file_state(db)[0] == before
    assert triggers(db) == LEGACY_TRIGGERS


def test_invalid_import_leaves_legacy_database_unchanged(db):
    make_pre_change_db(db)
    before = file_state(db)
    proc = cli(db, "import", BAD_STAFF, BAD_GRANTS, "--as-of", "2026-12-10")
    assert proc.returncode == 2
    assert file_state(db) == before


@pytest.mark.parametrize("fail_after", ["findings_no_update", "runs_no_delete"])
def test_failed_upgrade_leaves_no_partial_trigger_set(db, monkeypatch, fail_after):
    make_pre_change_db(db)
    before = file_state(db)[0]
    statements = list(reviewer.SCHEMA_STATEMENTS)
    at = next(i for i, s in enumerate(statements) if f"EXISTS {fail_after} " in s) + 1
    statements.insert(at, "CREATE TABLE runs (id INTEGER)")  # fails: table already exists
    monkeypatch.setattr(reviewer, "SCHEMA_STATEMENTS", statements)

    conn = connect(db)
    with pytest.raises(sqlite3.OperationalError, match="already exists"):
        record_decision(conn, 1, "E002", "Escalate", "R", WHY_ESCALATE)
    conn.close()

    assert triggers(db) == LEGACY_TRIGGERS  # none of the new triggers survived
    assert file_state(db)[0] == before


# --- read-only files and other SQLite errors -----------------------------------

@pytest.mark.parametrize("schema", ["1527fb5", "upgraded"])
@pytest.mark.parametrize("command", ["import", "decide"])
def test_write_to_read_only_database_is_a_clear_error(db, make_readonly, schema, command):
    (make_pre_change_db if schema == "1527fb5" else make_upgraded_db)(db)
    make_readonly(db)
    before = file_state(db)
    if command == "import":
        proc = cli(db, "import", STAFF, GRANTS, "--as-of", "2026-12-11")
    else:
        proc = cli(db, "decide", 1, "--account", "E002", "--decision", "Escalate",
                   "--reviewer", "Reviewer (demo)", "--rationale", WHY_ESCALATE)
    assert proc.returncode == 1
    assert proc.stdout == ""
    assert proc.stderr.strip() == (
        f"Error: cannot write to {db}: the database is read-only. Nothing saved.")
    assert file_state(db) == before


def test_readonly_check_is_targeted(db):
    make_upgraded_db(db)
    conn = reviewer.connect_readonly(db)
    with pytest.raises(sqlite3.OperationalError) as readonly:
        conn.execute("INSERT INTO runs VALUES (9, 'd', 's', 'g', 0, 't')")
    with pytest.raises(sqlite3.OperationalError) as missing_table:
        conn.execute("SELECT * FROM no_such_table")
    conn.close()
    assert reviewer.is_readonly_error(readonly.value)
    assert not reviewer.is_readonly_error(missing_table.value)


def test_unrelated_sqlite_error_keeps_its_real_cause(db):
    make_upgraded_db(db)
    blocker = sqlite3.connect(db, isolation_level=None)
    blocker.execute("BEGIN EXCLUSIVE")  # another writer holds the lock
    try:
        proc = cli(db, "decide", 1, "--account", "E002", "--decision", "Escalate",
                   "--reviewer", "Reviewer (demo)", "--rationale", WHY_ESCALATE)
    finally:
        blocker.execute("ROLLBACK")
        blocker.close()
    assert proc.returncode == 1
    assert "sqlite3.OperationalError: database is locked" in proc.stderr
    assert "read-only" not in proc.stderr


# --- unusable database files (Phase 2.5) ----------------------------------------

def not_sqlite(path):
    path.write_text("id,status,role\nE001,active,IT\n")


def zero_bytes(path):
    path.write_bytes(b"")


def foreign_sqlite(path):
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE notes (x)")
    conn.commit()
    conn.close()


NOT_A_DATABASE = ("Error: {db} is not a usable IAAGP database (SQLite says: file is not a database). "
                  "Check the --db path: it should be a file created by an import. Nothing was changed.")
NO_TABLES = ("Error: {db} is a SQLite file but not an IAAGP database (it has no review tables). "
             "Check the --db path, or run an import first. Nothing was changed.")
DECIDE = ["decide", 1, "--account", "E002", "--decision", "Escalate",
          "--reviewer", "Reviewer (demo)", "--rationale", WHY_ESCALATE]


@pytest.mark.parametrize("args", [["list"], ["show", 1], DECIDE,
                                  ["import", STAFF, GRANTS, "--as-of", "2026-12-10"]],
                         ids=["list", "show", "decide", "import"])
def test_cli_non_sqlite_database_is_a_clear_error_and_unchanged(db, args):
    not_sqlite(db)
    before = file_state(db)
    r = cli(db, *args)
    assert (r.returncode, r.stdout) == (1, "")
    assert r.stderr.strip() == NOT_A_DATABASE.format(db=db)
    assert "Traceback" not in r.stderr
    assert file_state(db) == before


@pytest.mark.parametrize("make", [zero_bytes, foreign_sqlite], ids=["zero-byte", "other-sqlite"])
@pytest.mark.parametrize("args", [["list"], ["show", 1]], ids=["list", "show"])
def test_cli_reading_a_database_without_review_tables_is_a_clear_error(db, make, args):
    make(db)
    before = file_state(db)
    r = cli(db, *args)
    assert (r.returncode, r.stdout) == (1, "")  # no stray list header
    assert r.stderr.strip() == NO_TABLES.format(db=db)
    assert file_state(db) == before


@pytest.mark.parametrize("make", [zero_bytes, foreign_sqlite], ids=["zero-byte", "other-sqlite"])
def test_cli_decide_without_review_tables_rolls_back(db, make):
    make(db)
    before = file_state(db)
    r = cli(db, *DECIDE)
    assert (r.returncode, r.stderr.strip()) == (1, "Error: No finding with ID 1")
    assert file_state(db)[0] == before[0]  # the schema setup was rolled back


def test_database_problem_keeps_unrelated_errors():
    assert reviewer.database_problem(sqlite3.OperationalError("database is locked"), "x.db") is None
