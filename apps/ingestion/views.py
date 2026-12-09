from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from django_htmx.http import HttpResponseClientRedirect

from apps.accounts.decorators import require_job_access, require_offering_access
from apps.core.navigation import offering_tabs, safe_reverse

from .forms import SyllabusUploadForm
from .models import IngestionJob
from .services import create_syllabus_job, discard_job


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
        request, "ingestion/start.html", _ctx(offering, perms_for, form=form, has_setup=has_setup, recent_jobs=recent_jobs)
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
