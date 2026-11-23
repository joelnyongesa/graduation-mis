# 0007. Demo mode with real per-role logins

## Status

Accepted — 2026-11-22

## Context

The public demo must let a visitor (for example, an interviewer) try the system quickly and see how access
differs by role. Role scoping is a core feature: a Field Mentor sees only assigned areas, a Government Viewer
sees only aggregates. A demo that hides this does not demonstrate the system. At the same time, a shortcut
around authentication would be a security weakness that could leak into a real deployment.

## Decision

- When `DEMO_MODE=True`, `seed_demo` creates **one demo account per role**: Programme Admin, M&E Officer,
  Field Mentor and Government Viewer. Emails use `example.org` (for example, `mentor.demo@example.org`).
- They are **real Django users** with a password taken from `DEMO_USER_PASSWORD`.
- The login page shows one-tap demo buttons. Each button submits the **normal login form** with that
  account's credentials. There is **no authentication bypass**: no special view, no passwordless session.
- Demo users cannot change their password or email.
- Demo data is reset nightly (scheduled job).
- `DEMO_MODE` defaults to `False`. It must never be enabled on a real deployment.

Accounts are created in Phase 2 (`seed_demo`); the login buttons arrive in Phase 7; the demo logins are
listed in the README in Phase 9.

## Consequences

- Visitors can switch roles and see real permission scoping.
- The same login, session and permission code runs in demo and real use; nothing demo-specific sits in the
  authentication path.
- The demo password is effectively public. Anyone can log in as any demo role and change demo data. This is
  acceptable because data is synthetic and reset nightly, and demo users cannot change credentials.
- Demo accounts could be abused (for example, filling the database). Nightly reset limits the damage.
- If `DEMO_MODE=True` is set by mistake on a real deployment, known credentials would exist. Deployment
  docs and checks must make this hard to do by accident.
- `seed_demo` must run inside the production image for the nightly reset, so `Faker` is a runtime
  dependency, not a dev-only one. It adds a few MB to the image and is imported only by `apps/core/demo.py`.

## Alternatives considered

- **A single passwordless demo account.** Rejected: an authentication bypass is a risk if it ships to a real
  deployment, and one account cannot demonstrate role scoping.
- **No demo; screenshots and video only.** Rejected: visitors cannot try the system.
- **Visitor self-registration.** Rejected: adds account-management features outside scope, and visitors
  would still need roles assigned.
