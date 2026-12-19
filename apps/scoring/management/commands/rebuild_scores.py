from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import ProgramMembership
from apps.catalog.models import CourseOffering
from apps.catalog.selectors import po_set_for_student
from apps.scoring.engine import compute_student_profile
from apps.scoring.loaders import load_student_inputs
from apps.scoring.models import StudentPOScore
from apps.scoring.snapshots import refresh_views, snapshot_offering

# The column keeps 20 decimals while the engine works to 28 digits, so exact equality is
# impossible. 1e-15 is a million times finer than anything a dashboard can show.
TOLERANCE = Decimal("1e-15")


class Command(BaseCommand):
    help = "Rebuild score snapshots and materialized views, or verify them with --check."

    def add_arguments(self, parser):
        parser.add_argument("--offering", type=int, help="Only this offering id")
        parser.add_argument(
            "--check",
            action="store_true",
            help="Compare stored cumulative PO scores with a live engine run; write nothing",
        )

    def handle(self, *args, offering=None, check=False, **options):
        if check:
            mismatches = self._check()
            self.stdout.write(f"{mismatches} mismatches")
            if mismatches:
                raise CommandError("Snapshots differ from the engine. Run rebuild_scores without --check.")
            return

        qs = CourseOffering.objects.select_related("course__program").order_by("pk")
        if offering:
            qs = qs.filter(pk=offering)
        offerings = students = 0
        for off in qs.iterator():
            students += snapshot_offering(off)
            offerings += 1
        refresh_views()
        self.stdout.write(self.style.SUCCESS(f"Rebuilt snapshots for {offerings} offerings ({students} student refreshes)."))

    def _check(self) -> int:
        mismatches = 0
        memberships = ProgramMembership.objects.filter(role=ProgramMembership.Role.STUDENT).select_related("user", "program")
        for m in memberships.iterator():
            student = m.user
            po_ids = set(po_set_for_student(student, m.program).outcomes.values_list("id", flat=True))
            live = {
                po: node.score
                for po, node in compute_student_profile(load_student_inputs(student)).po_scores.items()
                if po in po_ids
            }
            stored = dict(
                StudentPOScore.objects.filter(
                    student=student,
                    scope=StudentPOScore.Scope.CUMULATIVE,
                    program_outcome_id__in=po_ids,
                ).values_list("program_outcome_id", "score")
            )
            for po_id in live.keys() | stored.keys():
                a, b = live.get(po_id), stored.get(po_id)
                if (a is None) != (b is None) or (a is not None and abs(a - b) > TOLERANCE):
                    mismatches += 1
                    self.stderr.write(f"{student.email} PO id {po_id}: live={a} stored={b}")
        return mismatches
