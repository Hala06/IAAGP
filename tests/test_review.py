import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from review import review  # noqa: E402

ASOF = date(2026, 12, 10)


def reasons(staff, grants):
    return [r["review"] for r in review(staff, grants, ASOF)]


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


def test_row_numbers_match_csv_lines():
    grants = [dict(id="X", access="read", expires="")] * 2
    assert [r["row"] for r in review([], grants, ASOF)] == [2, 3]
