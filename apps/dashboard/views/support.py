"""Raw Kobo submissions, the support page for Programme Admins (wireframes 11 and M12, ADR 0014).

Status tiles for the last 7 days, a filterable list and a detail panel for one submission. HTMX
swaps only the detail panel when a row is picked; without JavaScript the whole page reloads.
Payload values that are personal data are always hidden (ADR 0016).
"""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID

from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpRequest, HttpResponse, QueryDict
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_http_methods

from apps.core.permissions import Capability
from apps.integrations.kobo.models import FormMapping, RawSubmission, SubmissionStatus
from apps.integrations.kobo.selectors import (
    form_slugs_for_user,
    payload_for_display,
    submission_summary,
    submissions_for_user,
)
from apps.integrations.kobo.services import reprocess_submission

from ..access import access
from .common import is_htmx, paginate, render_page

SUMMARY_DAYS = 7
DUPLICATE = "duplicate"
STATUS_FILTERS = {*SubmissionStatus.values, DUPLICATE}
STATUS_BADGES = {
    SubmissionStatus.PROCESSED: "b-green",
    SubmissionStatus.REJECTED: "b-red",
    SubmissionStatus.RECEIVED: "b-blue",
}


def short_uuid(value: str | None) -> str:
    """ "a41f…9c02" for a long UUID; the value itself when short; a dash when missing."""
    if not value:
        return "—"
    return f"{value[:4]}…{value[-4:]}" if len(value) > 12 else value


def _uuid(raw: str) -> UUID | None:
    try:
        return UUID(raw)
    except ValueError:
        return None


def _detail(submission: RawSubmission) -> dict[str, object]:
    mapping = (
        submission.mapping or FormMapping.objects.filter(form_slug=submission.form_slug).first()
    )
    errors = (
        [
            (field, " ".join(str(m) for m in messages))
            for field, messages in submission.error_detail.items()
        ]
        if isinstance(submission.error_detail, dict)
        else []
    )
    return {
        "submission": submission,
        "badge": STATUS_BADGES.get(SubmissionStatus(submission.status), "b-gray"),
        "errors": errors,
        "payload": payload_for_display(submission),
        "mapping_url": reverse("admin:kobo_formmapping_change", args=[mapping.pk])
        if mapping
        else "",
        "can_reprocess": submission.status != SubmissionStatus.PROCESSED,
    }


@login_required
@require_http_methods(["GET", "POST"])
def submissions(request: HttpRequest, code: str) -> HttpResponse:
    """List, summary and detail of the programme's raw submissions; POST reprocesses one."""
    acc = access(request, code, Capability.EDIT_PROGRAMME_CONFIG, active="submissions")
    user = acc.membership.user
    rows = submissions_for_user(user, acc.programme)

    if request.method == "POST":
        submission_id = _uuid(request.POST.get("submission", ""))
        submission = rows.filter(pk=submission_id).first() if submission_id else None
        if submission is None or submission.status == SubmissionStatus.PROCESSED:
            raise Http404
        reprocess_submission(submission)
        query = QueryDict(mutable=True)
        for key in ("form", "status"):
            if request.POST.get(key):
                query[key] = request.POST[key]
        query["submission"] = str(submission.pk)
        query["reprocessed"] = "1"
        return redirect(f"{reverse('dashboard:submissions', args=[code])}?{query.urlencode()}")

    forms = form_slugs_for_user(user, acc.programme)
    form = request.GET.get("form", "")
    if form and form in forms:
        rows = rows.filter(form_slug=form)
    else:
        form = ""
    summary = submission_summary(rows, timezone.now() - timedelta(days=SUMMARY_DAYS))
    status = request.GET.get("status", "")
    if status == DUPLICATE:
        rows = rows.filter(duplicate_count__gt=0)
    elif status in SubmissionStatus.values:
        rows = rows.filter(status=status)
    else:
        status = ""
    page = paginate(request, rows.select_related("mapping"))

    selected_id = _uuid(request.GET.get("submission", ""))
    selected = (
        rows.select_related("mapping").filter(pk=selected_id).first() if selected_id else None
    )
    if selected_id and selected is None:
        raise Http404
    if selected is None and not request.GET.get("submission"):
        selected = next(iter(page), None)
    detail = _detail(selected) if selected else None
    context = {
        "page_title": _("Raw submissions"),
        "forms": forms,
        "form": form,
        "status": status,
        "summary": summary,
        "page": page,
        "items": [
            (
                s,
                short_uuid(s.submission_uuid),
                STATUS_BADGES.get(SubmissionStatus(s.status), "b-gray"),
            )
            for s in page
        ],
        "selected": selected,
        "detail": detail,
        "reprocessed": request.GET.get("reprocessed") == "1",
        "phone_detail": bool(request.GET.get("submission")),
    }
    if is_htmx(request) and request.headers.get("HX-Target") == "sup-detail":
        return render_page(
            request,
            acc,
            "dashboard/support/page.html",
            context,
            partial="dashboard/support/_detail.html",
        )
    return render_page(request, acc, "dashboard/support/page.html", context)
