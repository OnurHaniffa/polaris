from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from django_htmx.http import HttpResponseClientRedirect

from apps.accounts.decorators import require_job_access, require_offering_access
from apps.catalog.selectors import active_po_set
from apps.core.navigation import offering_tabs, safe_reverse

from .forms import ObsImportForm, SyllabusUploadForm
from .models import IngestionJob
from .review import ReviewForm, course_mismatches
from .services import apply_syllabus_job, create_obs_job, create_syllabus_job, discard_job, offering_has_grades, save_review
from .validation import ReviewDraft


def _review_url(job):
    """The review screen (S6-02). None until that URL exists, so a READY job shows a card instead."""
    return safe_reverse("ingestion:review", job_id=job.pk)


def _ctx(offering, perms_for, **extra):
    return {"offering": offering, "perms_for": perms_for, "tabs": offering_tabs(offering, "outcomes:setup"), **extra}


@login_required
@require_http_methods(["GET", "POST"])
@require_offering_access(edit=True)
def start(request, *, offering, perms_for, **_):
    form = SyllabusUploadForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        try:
            job = create_syllabus_job(request.user, offering, form.cleaned_data["file"], media_type=form.media_type)
        except ValidationError as e:
            form.add_error(None, e)
        else:
            return redirect("ingestion:job", job_id=job.pk)
    has_setup = offering.learning_outcomes.exists() or offering.assessments.exists()
    recent_jobs = offering.ingestion_jobs.filter(kind=IngestionJob.Kind.SYLLABUS)[:5]
    return render(
        request,
        "ingestion/start.html",
        _ctx(
            offering,
            perms_for,
            form=form,
            obs_form=ObsImportForm(),
            has_setup=has_setup,
            recent_jobs=recent_jobs,
        ),
    )


@login_required
@require_POST
@require_offering_access(edit=True)
def start_obs(request, *, offering, perms_for, **_):
    form = ObsImportForm(request.POST)
    if form.is_valid():
        try:
            job = create_obs_job(request.user, offering, form.cleaned_data["url"])
        except ValidationError as e:  # daily limit, or the term closed meanwhile
            form.add_error(None, e)
        else:
            return redirect("ingestion:job", job_id=job.pk)
    return render(
        request,
        "ingestion/start.html",
        _ctx(
            offering,
            perms_for,
            form=SyllabusUploadForm(),
            obs_form=form,
            active_tab="obs",
            has_setup=offering.learning_outcomes.exists() or offering.assessments.exists(),
            recent_jobs=offering.ingestion_jobs.filter(kind=IngestionJob.Kind.SYLLABUS)[:5],
        ),
        status=400,
    )


@login_required
@require_GET
@require_job_access
def job(request, *, job, offering, perms_for, **_):
    review_url = _review_url(job) if job.status == IngestionJob.Status.READY else None
    if review_url:
        return redirect(review_url)
    return render(request, "ingestion/job.html", _ctx(offering, perms_for, job=job))


@login_required
@require_GET
@require_job_access
def status(request, *, job, offering, perms_for, **_):
    """The polled partial. Running: the card with hx-trigger, so HTMX asks again in 2 s.
    Ready: send the browser to the review screen. Failed or discarded: the card without the trigger."""
    review_url = _review_url(job) if job.status == IngestionJob.Status.READY else None
    if review_url:
        if request.htmx:
            return HttpResponseClientRedirect(review_url)
        return redirect(review_url)
    return render(request, "ingestion/job.html#status", {"job": job, "offering": offering})


@login_required
@require_POST
@require_job_access
def discard(request, *, job, offering, perms_for, **_):
    """End an upload at any point before Apply. Nothing in the course changes."""
    try:
        discard_job(request.user, job)
    except ValidationError as e:
        messages.error(request, " ".join(e.messages))
        return redirect("ingestion:job", job_id=job.pk)
    messages.info(request, "Upload discarded. Nothing was changed.")
    return redirect("catalog:offering", offering_id=offering.pk)


def _review_context(job, offering, perms_for, form):
    a_lo_grid, lo_po_grid = form.grids()
    return _ctx(
        offering,
        perms_for,
        job=job,
        form=form,
        a_lo_grid=a_lo_grid,
        lo_po_grid=lo_po_grid,
        warnings=form.draft.warnings,
        mismatches=course_mismatches(form.draft, offering),
        has_setup=offering.learning_outcomes.exists() or offering.assessments.exists(),
        has_grades=offering_has_grades(offering),  # the same rule Apply uses, so the page never disagrees
    )


@login_required
@require_http_methods(["GET", "POST"])
@require_job_access
def review(request, *, job, offering, perms_for, **_):
    """Everything the model found, editable. Save draft stores the edits on the job; nothing touches
    the course until Apply."""
    if job.status != IngestionJob.Status.READY:
        return redirect("ingestion:job", job_id=job.pk)
    draft = ReviewDraft.from_json(job.result["draft"])
    form = ReviewForm(draft, active_po_set(offering.course.program), data=request.POST if request.method == "POST" else None)
    if request.method == "POST":
        if form.is_valid():
            try:
                save_review(request.user, job, form.to_draft())
            except ValidationError as e:
                messages.error(request, " ".join(e.messages))
                return redirect("ingestion:job", job_id=job.pk)
            messages.success(request, "Draft saved. Nothing has been written to the course yet.")
            return redirect("ingestion:review", job_id=job.pk)
        messages.error(request, "Some values need fixing. They are marked in red.")
    return render(request, "ingestion/review.html", _review_context(job, offering, perms_for, form))


@login_required
@require_POST
@require_job_access
def apply(request, *, job, offering, perms_for, **_):
    """The review form posts here via formaction: save the edits first, then apply, so a change
    typed just before clicking Apply is never lost."""
    if job.status != IngestionJob.Status.READY:
        return redirect("ingestion:job", job_id=job.pk)
    form = ReviewForm(ReviewDraft.from_json(job.result["draft"]), active_po_set(offering.course.program), data=request.POST)
    if not form.is_valid():
        messages.error(request, "Some values need fixing before applying. They are marked in red.")
        return render(request, "ingestion/review.html", _review_context(job, offering, perms_for, form), status=422)
    try:
        save_review(request.user, job, form.to_draft())
        apply_syllabus_job(request.user, job, replace=request.POST.get("replace") == "1")
    except ValidationError as e:
        messages.error(request, " ".join(e.messages))
        return redirect("ingestion:review", job_id=job.pk)
    messages.success(
        request,
        f"{offering.course.code} is set up from {job.original_filename}. "
        "AI-suggested PO weights are marked until you confirm them.",
    )
    return redirect("outcomes:mapping", offering_id=offering.pk)
