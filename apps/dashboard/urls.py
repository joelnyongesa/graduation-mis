"""Dashboard routes (SPEC.md §12). URLs carry programme codes and UUIDs only (§8.4)."""

from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.home, name="home"),
    path("theme/", views.set_theme, name="theme"),
    path("p/<str:code>/", views.overview, name="overview"),
    path("p/<str:code>/charts/graduation.json", views.chart_graduation, name="chart-graduation"),
    path("p/<str:code>/charts/status.json", views.chart_status, name="chart-status"),
    path("p/<str:code>/households/", views.households, name="households"),
    path("p/<str:code>/households/<uuid:pk>/", views.household_detail, name="household"),
    path(
        "p/<str:code>/participants/<uuid:pk>/reveal/<str:field>/",
        views.reveal,
        name="reveal",
    ),
    path("p/<str:code>/businesses/", views.businesses, name="businesses"),
    path("p/<str:code>/businesses/<uuid:pk>/", views.business_detail, name="business"),
    path("p/<str:code>/businesses/<uuid:pk>/visit/", views.record_visit, name="record-visit"),
    path("p/<str:code>/savings-groups/", views.savings_groups, name="savings-groups"),
    path(
        "p/<str:code>/savings-groups/<uuid:pk>/",
        views.savings_group_detail,
        name="savings-group",
    ),
    path("p/<str:code>/support/submissions/", views.submissions, name="submissions"),
    path("p/<str:code>/export/households.csv", views.export_households, name="export-households"),
    path(
        "p/<str:code>/export/participants-by-area.csv",
        views.export_aggregates,
        name="export-aggregates",
    ),
]
