"""API v1 routes under /api/<version>/ (SPEC.md §9)."""

from django.urls import path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.routers import DefaultRouter

from apps.integrations.kobo.views import KoboIngestView

from . import views

router = DefaultRouter(trailing_slash=True)
router.include_root_view = False
router.register("programmes", views.ProgrammeViewSet, basename="programme")
router.register("areas", views.AreaViewSet, basename="area")
router.register("cohorts", views.CohortViewSet, basename="cohort")
router.register("households", views.HouseholdViewSet, basename="household")
router.register("participants", views.ParticipantViewSet, basename="participant")
router.register("businesses", views.BusinessViewSet, basename="business")
router.register("savings-groups", views.SavingsGroupViewSet, basename="savings-group")
router.register("disbursements", views.DisbursementViewSet, basename="disbursement")
router.register("mentor-visits", views.MentorVisitViewSet, basename="mentor-visit")
router.register("surveys", views.SurveyViewSet, basename="survey")
router.register("graduation-results", views.GraduationResultViewSet, basename="graduation-result")

app_name = "api"

urlpatterns = [
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="api:schema"), name="docs"),
    # Kobo/ODK webhook (SPEC.md §10.1, ADR 0014); authenticated by the form's ingest token.
    path("integrations/kobo/<slug:form_slug>/", KoboIngestView.as_view(), name="kobo-ingest"),
    *router.urls,
]
