from django.urls import path

from . import views

app_name = "grading"

urlpatterns = [
    path("offerings/<int:offering_id>/grades/", views.sheet, name="sheet"),
    path(
        "offerings/<int:offering_id>/grades/cell/<int:assessment_id>/<int:enrollment_id>/",
        views.cell,
        name="cell",
    ),
    path("offerings/<int:offering_id>/grades/<int:assessment_id>/publish/", views.publish, name="publish"),
    path("offerings/<int:offering_id>/grades/<int:assessment_id>/unpublish/", views.unpublish, name="unpublish"),
    path("offerings/<int:offering_id>/grades/upload/", views.upload, name="upload"),
    path("offerings/<int:offering_id>/grades/upload/<int:job_id>/map/", views.upload_map, name="upload_map"),
    path("offerings/<int:offering_id>/grades/upload/<int:job_id>/preview/", views.upload_preview, name="upload_preview"),
    path("offerings/<int:offering_id>/grades/upload/<int:job_id>/confirm/", views.upload_confirm, name="upload_confirm"),
    path(
        "offerings/<int:offering_id>/grades/cell/<int:assessment_id>/<int:enrollment_id>/history/",
        views.cell_history,
        name="cell_history",
    ),
]
