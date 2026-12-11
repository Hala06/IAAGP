import re
import sqlite3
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

def test_cli_list_and_show_handle_short_grant_row(db, tmp_path):
    # From the f7559f4 review: a grant row with only an id is valid input, and
    # csv.DictReader stores its missing fields as None.
    short = tmp_path / "short_grants.csv"
    short.write_text("id,access,expires\nE001,admin,\nX100\n")
    imported = cli(db, "import", STAFF, short, "--as-of", "2026-12-10")
    assert imported.returncode == 0, imported.stderr
    assert imported.stdout.strip() == "Saved run 1 (review date 2026-12-10): 2 grants reviewed, 1 findings."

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
