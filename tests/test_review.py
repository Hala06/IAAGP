import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from review import GRANT_FIELDS, STAFF_FIELDS, InputError, load, review  # noqa: E402

ASOF = date(2026, 12, 10)


def reasons(staff, grants):
    return [r["review"] for r in review(staff, grants, ASOF)]


def staff_row(id="A", role="IT", status="active"):
    return dict(id=id, role=role, status=status)


def grant_row(id="A", access="read", expires=""):
    return dict(id=id, access=access, expires=expires)


# --- original five tests -------------------------------------------------

def test_clean_it_admin_has_no_findings():
    staff = [dict(id="A", role="IT", status="active")]
    grants = [dict(id="A", access="admin", expires="2026-12-10")]
    assert reasons(staff, grants) == [[]]


def test_former_employee_non_it_admin_expired():
    staff = [dict(id="B", role="Sales", status="left")]
    grants = [dict(id="B", access="admin", expires="2026-12-09")]
    assert reasons(staff, grants) == [
        ["Owner not confirmed active", "Admin outside approved IT role", "Expired grant"]
    ]


def test_unknown_owner():
    grants = [dict(id="Z", access="read", expires="")]
    assert reasons([], grants) == [["Unknown owner"]]


def test_duplicate_staff_id_rejected():
    staff = [dict(id="A", role="IT", status="active")] * 2
    with pytest.raises(ValueError):
        list(review(staff, [], ASOF))


def test_row_numbers_are_csv_record_numbers():
    grants = [dict(id="X", access="read", expires="")] * 2
    assert [r["row"] for r in review([], grants, ASOF)] == [2, 3]


# --- normalisation -------------------------------------------------------

def test_labels_compared_case_insensitively_after_trim():
    staff = [staff_row(id=" A ", role=" it ", status="Active ")]
    grants = [grant_row(id="A\t", access=" ADMIN ", expires=" 2026-12-10 ")]
    assert reasons(staff, grants) == [[]]


def test_mixed_case_labels_still_trigger_findings():
    staff = [staff_row(role=" Sales ", status="LEFT")]
    grants = [grant_row(access="Admin")]
    assert reasons(staff, grants) == [
        ["Owner not confirmed active", "Admin outside approved IT role"]
    ]


def test_report_keeps_original_values():
    raw_staff = staff_row(id=" A ", role=" it ")
    raw_grant = grant_row(id="A", access=" ADMIN ")
    [result] = review([raw_staff], [raw_grant], ASOF)
    assert result["grant"] == {"id": "A", "access": " ADMIN ", "expires": ""}
    assert result["owner"]["id"] == " A "
    assert result["owner"]["role"] == " it "


def test_ids_stay_case_sensitive():
    assert reasons([staff_row(id="e001")], [grant_row(id="E001")]) == [["Unknown owner"]]


def test_duplicate_staff_id_detected_after_trim():
    staff = [staff_row(id="A "), staff_row(id=" A")]
    with pytest.raises(InputError) as err:
        review(staff, [], ASOF, staff_name="staff.csv")
    assert err.value.problems == [
        "staff.csv record 3, field 'id': duplicate staff ID 'A' (first seen on record 2)"
    ]


# --- blank versus unknown IDs --------------------------------------------

def test_blank_staff_id_is_input_error():
    with pytest.raises(InputError, match="record 2, field 'id': staff ID is blank"):
        review([staff_row(id="  ")], [], ASOF)


def test_blank_grant_id_is_input_error():
    with pytest.raises(InputError, match="record 2, field 'id': grant owner ID is blank"):
        review([staff_row()], [grant_row(id=" ")], ASOF)


def test_unknown_grant_id_is_a_finding_not_an_error():
    assert reasons([staff_row()], [grant_row(id="Z")]) == [["Unknown owner"]]


# --- expiry dates --------------------------------------------------------

@pytest.mark.parametrize("bad", ["10/12/2026", "2026-13-01", "2026-02-30", "20261210", "soon"])
def test_malformed_expiry_names_file_row_field_and_format(bad):
    grants = [grant_row(), grant_row(expires=bad)]
    with pytest.raises(InputError) as err:
        review([staff_row()], grants, ASOF, grants_name="grants.csv")
    assert err.value.problems == [
        f"grants.csv record 3, field 'expires': got {bad!r}, expected a date as YYYY-MM-DD or blank"
    ]


def test_grant_is_valid_through_its_expiry_date():
    assert reasons([staff_row()], [grant_row(expires="2026-12-10")]) == [[]]


def test_grant_expires_the_day_after():
    assert reasons([staff_row()], [grant_row(expires="2026-12-09")]) == [["Expired grant"]]


def test_blank_expiry_is_allowed():
    assert reasons([staff_row()], [grant_row(expires="   ")]) == [[]]


def test_every_problem_reported_at_once():
    staff = [staff_row(id="")]
    grants = [grant_row(id=""), grant_row(expires="never")]
    with pytest.raises(InputError) as err:
        review(staff, grants, ASOF)
    assert len(err.value.problems) == 3


# --- CSV headers and the command line ------------------------------------

def write(tmp_path, name, text, encoding="utf-8"):
    path = tmp_path / name
    path.write_text(text, encoding=encoding)
    return path


def test_missing_header_is_reported_with_filename(tmp_path):
    path = write(tmp_path, "staff.csv", "id,status\nA,active\n")
    with pytest.raises(InputError) as err:
        load(path, STAFF_FIELDS)
    assert err.value.problems == [f"{path}: missing required column(s): role"]


def test_empty_file_is_missing_every_header(tmp_path):
    path = write(tmp_path, "grants.csv", "")
    with pytest.raises(InputError, match="id, access, expires"):
        load(path, GRANT_FIELDS)


def test_excel_byte_order_mark_does_not_hide_id_header(tmp_path):
    path = write(tmp_path, "staff.csv", "id,status,role\nA,active,IT\n", encoding="utf-8-sig")
    assert load(path, STAFF_FIELDS) == [{"id": "A", "status": "active", "role": "IT"}]


def run_cli(*args):
    return subprocess.run(
        [sys.executable, str(ROOT / "review.py"), *map(str, args)],
        capture_output=True, text=True,
    )


def test_cli_invalid_input_exits_nonzero_with_no_report(tmp_path):
    staff = write(tmp_path, "staff.csv", "id,status,role\nA,active,IT\n")
    grants = write(tmp_path, "grants.csv", "id,access,expires\nA,admin,31/12/2026\n")
    proc = run_cli(staff, grants)
    assert proc.returncode == 2
    assert proc.stdout == ""
    assert proc.stderr.splitlines() == [
        "Input error - no report produced:",
        f"  {grants} record 2, field 'expires': got '31/12/2026', "
        "expected a date as YYYY-MM-DD or blank",
    ]


def test_positions_are_record_numbers_not_physical_lines(tmp_path):
    # A blank line is skipped and a quoted multiline field is one record,
    # so the bad date below is record 4 even though it sits on physical line 6.
    text = 'id,access,expires\nA,"multi\nline",\n\nA,read,\nA,read,never\n'
    path = write(tmp_path, "grants.csv", text)
    with pytest.raises(InputError) as err:
        review([staff_row()], load(path, GRANT_FIELDS), ASOF, grants_name="g.csv")
    assert err.value.problems[0].startswith("g.csv record 4, field 'expires'")


def test_cli_demo_unchanged():
    proc = run_cli()
    assert proc.returncode == 0
    assert '"review": [' in proc.stdout


# --- structurally incomplete records (Phase 2.5) -----------------------------

MISSING = ("{name} record {n}, field '{f}': missing, the record has fewer columns than the header"
           " (give an empty value, e.g. a trailing comma, if there is none)")


def test_short_grant_record_is_an_input_error(tmp_path):
    path = write(tmp_path, "grants.csv", "id,access,expires\nA,read,\nX100\nB,admin\n")
    with pytest.raises(InputError) as err:
        review([staff_row()], load(path, GRANT_FIELDS), ASOF, grants_name="g.csv")
    assert err.value.problems == [
        MISSING.format(name="g.csv", n=3, f="access"),
        MISSING.format(name="g.csv", n=3, f="expires"),
        MISSING.format(name="g.csv", n=4, f="expires")]


def test_short_staff_record_is_an_input_error(tmp_path):
    path = write(tmp_path, "staff.csv", "id,status,role\nA,active,IT\nB,active\n")
    with pytest.raises(InputError) as err:
        review(load(path, STAFF_FIELDS), [grant_row()], ASOF, staff_name="s.csv")
    assert err.value.problems == [MISSING.format(name="s.csv", n=3, f="role")]


def test_explicitly_empty_optional_field_stays_valid(tmp_path):
    # The trailing comma gives expires = "" (empty), not a missing field.
    path = write(tmp_path, "grants.csv", "id,access,expires\nA,read,\n")
    [result] = review([staff_row()], load(path, GRANT_FIELDS), ASOF)
    assert result["grant"] == {"id": "A", "access": "read", "expires": ""}
    assert result["review"] == []


def test_explicitly_empty_required_value_keeps_its_own_error(tmp_path):
    # Present but empty is a different problem from missing.
    path = write(tmp_path, "grants.csv", "id,access,expires\n,read,\n")
    with pytest.raises(InputError) as err:
        review([staff_row()], load(path, GRANT_FIELDS), ASOF, grants_name="g.csv")
    assert err.value.problems == ["g.csv record 2, field 'id': grant owner ID is blank"]


def test_missing_non_required_column_is_not_an_error(tmp_path):
    # Only the required columns must be present in every record.
    path = write(tmp_path, "grants.csv", "id,access,expires,notes\nA,read,\n")
    assert reasons([staff_row()], load(path, GRANT_FIELDS)) == [[]]


def test_missing_fields_are_reported_with_every_other_problem(tmp_path):
    staff = write(tmp_path, "staff.csv", "id,status,role\nA,active\nA,active,IT\n")
    grants = write(tmp_path, "grants.csv", "id,access,expires\nA,read,soon\nB\n")
    with pytest.raises(InputError) as err:
        review(load(staff, STAFF_FIELDS), load(grants, GRANT_FIELDS), ASOF, "s.csv", "g.csv")
    assert err.value.problems == [
        MISSING.format(name="s.csv", n=2, f="role"),
        "s.csv record 3, field 'id': duplicate staff ID 'A' (first seen on record 2)",
        "g.csv record 2, field 'expires': got 'soon', expected a date as YYYY-MM-DD or blank",
        MISSING.format(name="g.csv", n=3, f="access"),
        MISSING.format(name="g.csv", n=3, f="expires")]


def test_cli_report_refuses_short_record(tmp_path):
    staff = write(tmp_path, "staff.csv", "id,status,role\nA,active,IT\n")
    grants = write(tmp_path, "grants.csv", "id,access,expires\nA,admin\n")
    proc = run_cli(staff, grants)
    assert (proc.returncode, proc.stdout) == (2, "")
    assert proc.stderr.splitlines()[1] == "  " + MISSING.format(name=grants, n=2, f="expires")


# --- stable reason codes (Phase 2.5) -----------------------------------------

def test_reason_codes_map_to_the_unchanged_descriptions():
    from review import REASON_CODES, REASONS
    assert REASONS == {
        "unknown_owner": "Unknown owner",
        "owner_not_active": "Owner not confirmed active",
        "admin_outside_it": "Admin outside approved IT role",
        "expired_grant": "Expired grant"}
    assert REASON_CODES == {d: c for c, d in REASONS.items()}


def test_report_still_uses_descriptions():
    staff = [staff_row("B", "Sales", "left")]
    grants = [grant_row("B", "admin", "2026-12-09"), grant_row("Z")]
    assert reasons(staff, grants) == [
        ["Owner not confirmed active", "Admin outside approved IT role", "Expired grant"],
        ["Unknown owner"]]
