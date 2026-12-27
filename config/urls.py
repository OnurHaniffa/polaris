from django.conf import settings
from django.contrib import admin
from django.urls import include, path

from apps.core import views as core_views

urlpatterns = [
    path("", core_views.home, name="home"),
    path("healthz", core_views.healthz, name="healthz"),
    path("ops/sentry-check/", core_views.sentry_check, name="sentry_check"),
    path("styleguide/", core_views.styleguide, name="styleguide"),
    path("program/", core_views.switch_program, name="switch_program"),
    path("i18n/setlang/", core_views.set_language, name="set_language"),
    path("", include("apps.accounts.urls")),
    path("", include("apps.catalog.urls")),
    path("", include("apps.outcomes.urls")),
    path("", include("apps.grading.urls")),
    path("", include("apps.ingestion.urls")),
    path("me/", include("apps.reports.urls_student")),
    path("", include("apps.reports.urls")),
    path("assistant/", include("apps.assistant.urls")),
    path("admin/", admin.site.urls),
]

if settings.DEBUG and "debug_toolbar" in settings.INSTALLED_APPS:
    urlpatterns += [path("__debug__/", include("debug_toolbar.urls"))]
