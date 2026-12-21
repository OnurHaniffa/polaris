from django.conf import settings
from django.contrib import admin
from django.urls import include, path

from apps.core import views as core_views

urlpatterns = [
    path("", core_views.home, name="home"),
    path("healthz", core_views.healthz, name="healthz"),
    path("styleguide/", core_views.styleguide, name="styleguide"),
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
