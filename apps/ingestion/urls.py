from django.urls import path

from . import views

app_name = "ingestion"

urlpatterns = [
    path("offerings/<int:offering_id>/syllabus/", views.start, name="start"),
    path("offerings/<int:offering_id>/syllabus/obs/", views.start_obs, name="start_obs"),
    path("ingestion/<int:job_id>/", views.job, name="job"),
    path("ingestion/<int:job_id>/status/", views.status, name="status"),
    path("ingestion/<int:job_id>/review/", views.review, name="review"),
    path("ingestion/<int:job_id>/apply/", views.apply, name="apply"),
    path("ingestion/<int:job_id>/discard/", views.discard, name="discard"),
]
