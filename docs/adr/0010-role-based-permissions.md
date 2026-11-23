# 0010. Role-based permissions: a capability matrix in code, scoping in selectors

## Status

Accepted — 2026-11-23

## Context

SPEC.md §7 defines what each role may do in a programme: Programme Admin, M&E Officer, Field Mentor,
Government Viewer (and API clients, which arrive with API keys in Phase 5). Some permissions are yes/no
("may record a disbursement"); some depend on the record ("a Field Mentor sees households in their own
areas only"); one depends on how much detail is shown ("a Government Viewer sees aggregates only").

The permission code must be easy to audit, impossible to bypass by forgetting a check, and testable
without a browser. A government ICT team with moderate Django skills must be able to read it.

`apps/core/permissions.py` is a Joel-owned module (SPEC.md §2): its tests are written first, and the
implementation sits in its own commit so it can be rewritten by hand.

## Decision

**1. The matrix is plain data.** `apps/core/permissions.py` defines a `Capability` enum (one member per
row of §7) and `ROLE_CAPABILITIES`, a mapping from each `Role` to the set of capabilities it has. There is
no logic in the table; reading it is reading §7.

**2. Deny by default.** `get_membership(user, programme)` returns the user's membership, or `None` when:
the user is anonymous or inactive, the programme is inactive, or the user has no membership in that
programme. `has_capability()` is `False` whenever there is no membership. `require()` raises
`PermissionDenied`. Nothing grants access implicitly.

**3. Superusers get no access to programme data.** Superusers exist for system administration in the
Django admin (§7). A superuser without a membership is denied like any other user. This keeps one rule
for everyone and stops an operations account becoming a back door to participant data.

**4. Two kinds of check, in two places.**

- *May this role do this at all?* → `has_capability` / `require`, called by views and viewsets (Phases 5
  and 7), and by the few services that need the actor (`reveal_identity`).
- *Which records?* → selectors (`selectors.*_for_user(user, programme)`). They filter by programme and,
  for area-scoped roles (Field Mentor), by the subtree of the mentor's assigned areas. A capability marked
  "own areas" in §7 is granted in the matrix; the area limit is applied by the selector.

Templates and serializers never decide access.

**5. Area subtree without a new column.** Areas form a tree at most six levels deep
(`MAX_ADMIN_LEVELS`). A record is in a mentor's scope when its area, or its area's parent, grandparent …
is one of the mentor's areas. This is one SQL query with an `OR` across up to six joins — no raw SQL, no
materialised path to keep in sync, no migration. If the tree ever becomes deep or large enough for this
to be slow, a materialised path column is the planned replacement.

Records without an area of their own are scoped through a related record: a business through its
owners' households, a mentor visit through its business (ADR 0012).

Area names are not personal data, so `areas_for_user` gives Government Viewers every area of the
programme: they need the names to read aggregates by area.

**6. Identity data.** Roles with `VIEW_IDENTITY_MASKED` see national ID and phone masked to the last three
characters. A value of three characters or fewer is hidden completely (`•••`), so masking never shows a
whole value. Seeing the full value is a separate action, `reveal_identity`, which requires
`REVEAL_IDENTITY`, checks the record is in scope, and writes an audit-log `access` entry naming the user,
the record and the field — never the value.

**7. Where the ❌ tests live.** §7 asks that each ❌ is proven against a representative view or endpoint.
No views exist until Phase 5 (API) and Phase 7 (dashboard). So:

- Phase 3 tests every role × capability cell against `permissions.py`, using an expected table written
  out separately in the test (not imported from the code under test), plus selector scoping tests.
- Phases 5 and 7 each add at least one view or endpoint test per ❌ as those views are built.

Phase 3's acceptance criterion is met at the permission layer; the view-level part is completed with the
views.

## Design note (for re-implementing `permissions.py` by hand)

- Inputs: a `User` (possibly anonymous), a `Programme`, a `Capability`. Output: bool, or a membership.
- One query: `ProgrammeMembership.objects.filter(user=user, programme=programme).first()`, after
  rejecting anonymous/inactive users and inactive programmes without a query.
- Look up `membership.role` in `ROLE_CAPABILITIES`; an unknown role has no capabilities.
- No caching: memberships change in the admin and must take effect on the next request.
- `AREA_SCOPED_ROLES` and `AGGREGATE_ONLY_ROLES` are sets the selectors consult; keep them next to the
  matrix so all role rules are in one file.

## Consequences

- Adding a capability means adding one enum member, one or more table entries and one row in the test's
  expected table. Changing who may do what is a one-line, reviewable diff.
- Until Phases 5 and 7 wire views to `require()` and the selectors, the permission layer protects nothing
  on its own; the Django admin remains superuser-only in the meantime.
- Each check costs one small query. Views that check several capabilities should call
  `get_membership` once and reuse it.
- Superusers who need to look at participant data must be given a membership like anyone else, which is
  audit-logged.

## Alternatives considered

- **Django's built-in model permissions and groups.** Global, not per programme, and cannot express
  "own areas". Would need object-level permissions on top.
- **An object-permission library (e.g. django-guardian).** One row per user per object; does not fit
  "every household under this ward" and adds a dependency.
- **Checks in templates or serializers.** Easy to forget on a new page; cannot be tested in one place.
- **Superusers as Programme Admins everywhere.** Convenient for support, but creates a second path to
  participant data that the role tests do not cover.
