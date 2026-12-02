# Handover: where the build stands and where to pick up

Last updated: 3 December 2026, at release **v0.9.0** (branch `feat/phase-8-export`). Read [SPEC.md](../SPEC.md) first: it is the
source of truth. This page says what is finished, what is owed, and how to work on this machine.

## 1. Status at a glance

| Phase (SPEC.md §16) | State | Tag |
|---|---|---|
| 1 Foundation | Done | v0.1.0 |
| 2 Core domain and configuration | Done | v0.2.0 |
| 3 Permissions | Done | v0.3.0 |
| 4 Livelihoods and monitoring | Done | v0.4.0 |
| 5 API v1 | Done | v0.5.0 |
| 6 Kobo ingestion | Done | v0.6.0 |
| 7 Dashboard | Done, then rebuilt to follow the wireframes | v0.7.0, v0.8.0 |
| 8 Export and data protection | Done ([ADR 0017](adr/0017-lakehouse-export-and-exit-flow.md)) | v0.9.0 |
| 9 Deployment and operations | **Next** | — |

`make check` at v0.9.0: lock check, ruff, mypy, no missing migrations, 2,004 tests passing, 97% coverage of
`apps/` (export 99%, Kobo services 95%).

## 2. What exists

- **Apps:** `core` (programmes, areas, users, roles, permissions, suppression, masking, demo seed),
  `participants`, `livelihoods`, `monitoring` (graduation engine), `integrations/kobo`,
  `integrations/export`, `api`, `dashboard`. Everything is on `main`; tags `v0.1.0`–`v0.9.0`. The
  repo has no remote yet.
- **Dashboard** follows the wireframes canvas: desktop, tablet, phone and
  dark. [ADR 0016](adr/0016-dashboard-follows-the-wireframes.md) lists where it deliberately differs.
  Views are one module per area in `apps/dashboard/views/`; all styling is `static/css/app.css` plus
  small per-page files in `static/css/pages/`.
- **Decisions:** ADRs 0001–0017 in [docs/adr/](adr/README.md). Read 0010 (permissions), 0011
  (suppression), 0012 (graduation), 0013 (API), 0014 (Kobo), 0016 (design) and 0017 (export and
  anonymisation) before changing those areas.

## 3. Phase 8 — what was done

Built on `feat/phase-8-export` (branched from `feat/design-implementation`), one commit per concern.
[ADR 0017](adr/0017-lakehouse-export-and-exit-flow.md) records every decision.

- **Export:** `apps/integrations/export/` (`contracts.py` is the allow-list of 14 entities;
  `services.py`, `storage.py`, `pseudonym.py`), `export_lakehouse`, `make export DATE=…`, contracts in
  [data-contracts/](data-contracts/README.md) with a test that keeps them equal to the code.
- **Anonymisation** now also empties visit notes of the participant's businesses and redacts their
  processed Kobo payloads; entry points: the household page, `anonymise_participant` command, admin
  action. The audit log masks visit notes.
- **Kobo** (Joel-owned): tests first in `788b6ea`, then the implementation in its own commit
  (Joel said "write it" on 3 December 2026): `redact_submissions_for_participant`,
  `purge_rejected_submissions` and its command (90-day retention).
- **Logs:** `apps/core/logging_filters.PiiRedactingFilter` on the console handler.

- **Found by a real export:** household, business and savings-group codes share the participant
  code format, so they are not exported (fix `7bf5060`). To check an export by hand, export the
  seeded dev database and compare every exported value with every participant's names, code, UUID,
  national ID and phone; the last run found no match.
- Audit entries for visit notes written before v0.9.0 still hold note text (synthetic data; a real
  deployment would need a clean-up).

## 4. Phase 9 — what it needs

Deploy workflow (Workload Identity Federation, Artifact Registry, migrate job, Cloud Run service,
health smoke test and automatic rollback), Cloud Run Jobs + Cloud Scheduler for the nightly
`export_lakehouse` and `purge_rejected_submissions`, Neon database, Secret Manager (including
`EXPORT_PSEUDONYM_SECRET`, at least 32 characters), `docs/DEPLOYMENT.md` (Compose on a VM and Cloud
Run), `docs/RUNBOOK.md` with a rollback tested once (record the date).

**Needs Joel:** a GCP project and billing, a Neon account, a GitHub remote (the repo has none yet),
the public demo URL, and the 2-minute demo video. **Can be done before those exist:** the deploy
workflow file, Compose-on-a-VM deployment (testable locally), `DEPLOYMENT.md`, `RUNBOOK.md`, and the
production settings review. Mark anything untested against real GCP as such.

## 5. Open items (not tied to a phase)

- Visual check of the dashboard in a real browser at desktop, 390 px and dark (pages are tested and
  smoke-tested on seeded data for every role, but no one has looked at them in a browser yet).
- `seed_demo` is slow (about 2.5 minutes for 600 households: one service call per household).
- Cohort end-before-start shows Django's raw constraint message (add `violation_error_message`).
- Enrolment shows "below the threshold" but does not refuse it; no service enforces
  `eligibility_threshold`. Decide whether it should.
- Board 11's "Reprocessed. Mentor visit created for KEN-B-000077" shows the record type only.

## 6. How to work on this machine (Windows)

- **Run everything in Docker.** Windows Application Control blocks the host Python that uv
  downloads; never try to bypass it. Checks:
  `docker compose --profile tools run --rm -T tools sh -c "uv sync --frozen -q && make check"`.
  `make` is not installed on the host.
- **Git Bash** crashed in earlier sessions (`add_item … errno 1`) but worked on 3 December 2026;
  PowerShell is the safe default for Docker commands. PowerShell pipes add a byte-order mark: write
  temporary files with `[IO.File]::WriteAllText(path, text, (New-Object Text.UTF8Encoding($false)))`,
  and never pipe a script into `manage.py shell`. Mount it instead
  (`-v <folder>:/scratch:ro`, then `sh -c 'python manage.py shell < /scratch/x.py'`).
- **Full suite timing:** about 9 minutes; about 16 with coverage. Run it in the background.
- **The dev database** (`graduation_mis`, seeded with 600 households) is reached from the tools
  container with `-e DJANGO_SETTINGS_MODULE=config.settings.local -e
  DATABASE_URL=postgres://graduation_mis:graduation_mis@db:5432/graduation_mis`.
- **`uv lock` in the tools image** needs `-e UV_FROZEN=0`, or it silently does nothing.
- **`docker compose build` fails** with a Bake entitlement prompt; use
  `docker build -t graduation-mis:dev .` (the image builds collectstatic, so any vendored CSS/JS with a
  `sourceMappingURL` to a missing file breaks the build; a test guards this).
- **The app container runs `migrate` on start.** Never run `migrate` while it is starting (a race
  crashed it once); restart the container instead.
- **Run ruff with `--no-cache`** in the tools container. A shared `.ruff_cache` made ruff panic
  ("wrong package cache") and three bind-mounted files were left as null bytes. After container runs
  that write files, check new files for null bytes before committing.
- **Ports:** Postgres on 127.0.0.1:5433 (5432 is taken), app on 8000.
- **Disk:** C: filled up twice and hung Docker. Check `(Get-PSDrive C).Free` before image builds.
- **Parallel agents:** worktree isolation fails here (drive-letter case), so agents share the main
  tree with strict file ownership, explicit `git add <paths>`, and their own test database
  (`-e DATABASE_URL=postgres://graduation_mis:graduation_mis@db:5432/graduation_mis_<x>`).

## 7. Working agreement reminders

- Joel prefers action over long planning: keep plans short and decide sensible defaults instead of
  asking question rounds; record real deviations in an ADR.
- Joel-owned modules (`apps/core/permissions.py`, `apps/integrations/kobo/`): tests first, the
  implementation in its own commit, and write it only after Joel says "write it" in that session.
- Small commits, Conventional Commit messages, `make check` green before saying done, docs and
  CHANGELOG in the same change.

## 8. Prompt for the next session

> Read SPEC.md and docs/HANDOVER.md, then start Phase 9 (deployment and operations) from §4 of the
> handover.
