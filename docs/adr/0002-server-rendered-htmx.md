# 0002. Server-rendered templates with HTMX

## Status

Accepted — 2026-11-22

## Context

Users are programme staff, field mentors and government viewers. Some work on low-bandwidth or unreliable
connections and on cheap phones. The system will be supported by a government ICT team that knows Django,
but may not have JavaScript framework skills. The UI is mostly lists, detail pages, filters, forms and a
few charts.

## Decision

Render pages on the server with Django templates. Use HTMX for partial updates (filters, tables, inline
forms), Pico CSS for styling and Chart.js for charts. Vendor all front-end assets under `static/vendor/`;
use no CDNs and no front-end build step. Pages must be readable without JavaScript.

## Consequences

- One codebase and one language for the team to maintain. No Node toolchain, no separate frontend deploy.
- Permissions and data scoping live in one place (selectors), used by both templates and the API.
- Pages are light and work on slow connections; vendored assets work where CDNs are blocked or slow.
- Charts are fed by small JSON endpoints that reuse the same selectors.
- Rich client-side interactivity (drag-and-drop, offline editing, complex live forms) is harder. We accept
  this; offline field capture is handled by KoboToolbox/ODK instead.
- Vendored assets must be updated by hand. Security updates for them need to be tracked manually.
- Each interaction is a server round trip, so very chatty UIs would feel slower than in a SPA.

## Alternatives considered

- **Single-page app (React, Vue or similar) with a JSON API.** Rejected: a second codebase and toolchain,
  heavier pages, and skills the receiving team may not have.
- **Plain templates with no HTMX.** Rejected: full page reloads for every filter change are slow on poor
  connections. HTMX adds partial updates for one small, vendored file.
