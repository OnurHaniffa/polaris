# apps/reports/urls.py
from django.urls import path

from . import views

app_name = "reports"

urlpatterns = [
    path("department/terms/<int:term_id>/deadline/", views.term_deadline, name="term_deadline"),
    path("reminders/unsubscribe/<str:token>/", views.reminders_unsubscribe, name="reminders_unsubscribe"),
    path("verify/<str:code>/", views.verify_transcript, name="verify_transcript"),
    path("department/students/<int:user_id>/", views.department_student, name="department_student"),
    path(
        "department/students/<int:user_id>/po/<int:po_id>/",
        views.department_student_po,
        name="department_student_po",
    ),
    path("offerings/<int:offering_id>/results/", views.course_results, name="results"),
    path("department/", views.department, name="department"),
    path("department/attainment/<int:po_id>/", views.attainment_students, name="attainment_students"),
    path("offerings/<int:offering_id>/export/<str:fmt>/", views.course_export, name="course_export"),
    path("department/export/<str:fmt>/", views.department_export, name="department_export"),
    path("exports/<int:export_id>/", views.export_status, name="export_status"),
    path("offerings/<int:offering_id>/history/", views.offering_history, name="history"),
    path("department/history/", views.department_history, name="department_history"),
]
