from decimal import Decimal
from io import StringIO

import pytest
from django.core.management import CommandError, call_command

from apps.core.tests.scenarios import elif_scenario
from apps.scoring.models import StudentPOScore

pytestmark = pytest.mark.django_db(transaction=True)


def _run(*args):
    out, err = StringIO(), StringIO()
    call_command("rebuild_scores", *args, stdout=out, stderr=err)
    return out.getvalue(), err.getvalue()


def test_check_reports_zero_after_rebuild():
    elif_scenario()
    _run()
    out, _err = _run("--check")
    assert "0 mismatches" in out


def test_check_fails_when_snapshots_are_missing():
    elif_scenario()  # grades are published but nothing was snapshotted yet
    with pytest.raises(CommandError):
        _run("--check")


def test_check_detects_a_tampered_snapshot():
    elif_scenario()
    _run()
    StudentPOScore.objects.filter(scope="cumulative").update(score=Decimal("1"))
    with pytest.raises(CommandError):
        _run("--check")


def test_check_writes_nothing():
    elif_scenario()
    _run()
    before = list(StudentPOScore.objects.order_by("pk").values_list("pk", "score", "computed_at"))
    _run("--check")
    after = list(StudentPOScore.objects.order_by("pk").values_list("pk", "score", "computed_at"))
    assert before == after


def test_rebuild_single_offering():
    s = elif_scenario()
    out, _err = _run("--offering", str(s.offering.pk))
    assert "1 offerings" in out
    assert StudentPOScore.objects.filter(student=s.student, scope="cumulative").exists()
