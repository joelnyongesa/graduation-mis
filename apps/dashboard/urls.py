"""Dashboard routes (SPEC.md §12, ADR 0016). URLs carry programme codes and UUIDs only (§8.4)."""

from django.urls import path

from .views import (
    auth,
    enrol,
    exports,
    graduation,
    households,
    livelihoods,
    mentor,
    overview,
    support,
)

app_name = "dashboard"

P = "p/<str:code>/"

urlpatterns = [
    path("", auth.home, name="home"),
    path("theme/", auth.set_theme, name="theme"),
    # overview (03, M03) and Government Viewer aggregates (12, M13)
    path(P, overview.overview, name="overview"),
    path(P + "aggregates/", overview.aggregates, name="aggregates"),
    # households (04, 05, M05, M06)
    path(P + "households/", households.household_list, name="households"),
    path(P + "households/<uuid:pk>/", households.household_detail, name="household"),
    path(P + "households/<uuid:pk>/survey/", households.add_survey, name="add-survey"),
    path(P + "households/<uuid:pk>/consent/", households.consent_history, name="consent"),
    path(P + "participants/<uuid:pk>/reveal/", households.reveal, name="reveal"),
    path(P + "participants/<uuid:pk>/withdraw/", households.withdraw_consent, name="withdraw"),
    path(P + "participants/<uuid:pk>/exit/", households.exit_participant, name="exit"),
    # enrolment (06, M07)
    path(P + "enrol/", enrol.enrol, name="enrol"),
    path(P + "enrol/areas/", enrol.area_options, name="enrol-areas"),
    path(P + "enrol/score/", enrol.score, name="enrol-score"),
    # livelihoods (07, 08, 09, M08, M09, M10)
    path(P + "businesses/", livelihoods.business_list, name="businesses"),
    path(P + "businesses/<uuid:pk>/", livelihoods.business_detail, name="business"),
    path(P + "businesses/<uuid:pk>/tranche/", livelihoods.record_tranche, name="record-tranche"),
    path(P + "businesses/<uuid:pk>/status/", livelihoods.change_status, name="business-status"),
    path(P + "savings-groups/", livelihoods.savings_groups, name="savings-groups"),
    path(P + "savings-groups/<uuid:pk>/", livelihoods.savings_group_detail, name="savings-group"),
    # Field Mentor (13, 14)
    path(P + "mentor/", mentor.mentor_home, name="mentor-home"),
    path(P + "visits/new/", mentor.record_visit, name="visit-new"),
    # graduation (10, M11)
    path(P + "graduation/", graduation.graduation, name="graduation"),
    # support (11, M12)
    path(P + "support/submissions/", support.submissions, name="submissions"),
    # CSV downloads
    path(P + "export/overview.csv", exports.overview_csv, name="export-overview"),
    path(P + "export/households.csv", exports.households_csv, name="export-households"),
    path(P + "export/businesses.csv", exports.businesses_csv, name="export-businesses"),
    path(P + "export/graduation.csv", exports.graduation_csv, name="export-graduation"),
    path(
        P + "export/savings-groups/<uuid:pk>.csv",
        exports.savings_group_csv,
        name="export-savings-group",
    ),
    path(P + "export/aggregates.csv", exports.aggregates_csv, name="export-aggregates"),
]
