# Handover: where the build stands and where to pick up

Last updated: 2 December 2026, at release **v0.8.0**. Read [SPEC.md](../SPEC.md) first: it is the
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
| 8 Export and data protection | **Next** — partly done (see §3) | — |
| 9 Deployment and operations | Not started | — |

`make check` at v0.8.0: lock check, ruff, mypy, no missing migrations, 1,837 tests passing.

## 2. What exists

- **Apps:** `core` (programmes, areas, users, roles, permissions, suppression, masking, demo seed),
  `participants`, `livelihoods`, `monitoring` (graduation engine), `integrations/kobo`, `api`,
  `dashboard`.
- **Dashboard** follows the wireframes canvas: desktop, tablet, phone and
  dark. [ADR 0016](adr/0016-dashboard-follows-the-wireframes.md) lists where it deliberately differs.
  Views are one module per area in `apps/dashboard/views/`; all styling is `static/css/app.css` plus
  small per-page files in `static/css/pages/`.
- **Decisions:** ADRs 0001–0016 in [docs/adr/](adr/README.md). Read 0010 (permissions), 0011
  (suppression), 0012 (graduation), 0013 (API), 0014 (Kobo) and 0016 (design) before changing those
  areas.

## 3. Phase 8 — what is left

Already built during the v0.8.0 dashboard work:

- `participants.services.anonymise_participant(participant, reason, *, by)` and
  `withdraw_consent(participant, *, by)` (SPEC.md §8.7–8.8), tested in
  `tests/participants/test_anonymise.py`, offered on the household page behind a confirmation step.

Still owed (acceptance: "export tests prove no identity columns; anonymisation test passes"):

1. **Lakehouse export** (`apps/integrations/export/`, SPEC.md §10.2): `export_lakehouse --date`
   (default yesterday UTC) and `--full`; one Parquet file per entity to `EXPORT_URI`
   (`<entity>/dt=YYYY-MM-DD/part-000.parquet`); incremental by `updated_at`; pseudonymous
   `participant_key` = HMAC-SHA256(participant UUID, `EXPORT_PSEUDONYM_SECRET`); never names, national
   IDs, phones, eligibility answers or visit notes. Needs `pyarrow` (listed in §4; add with
   `UV_FROZEN=0 uv add pyarrow` in the tools container) and `google-cloud-storage` for production only.
2. **Data contracts:** one `docs/data-contracts/<entity>.md` per exported entity, with
   `schema_version`; changing one bumps its version and the CHANGELOG.
3. **Anonymisation entry points:** a management command and a Django admin action, both with
   confirmation, calling the existing service.
4. **Kobo payloads on anonymisation:** redact any `RawSubmission.payload` that still holds the
   participant's data (TODO in ADR 0014 and DATA_PROTECTION.md), and decide a retention limit for
   rejected submissions.
5. **PII log filter:** a logging filter that redacts known PII keys, wired into `LOGGING`, with a test
   (§8.3).
6. **Mentor-visit notes:** decide how notes are handled by anonymisation and the export (open TODO in
   DATA_PROTECTION.md). The export should leave them out.
7. **Tests (§11.5, §11.6):** no identity columns ever appear; the key is stable across runs;
   incremental vs full; anonymisation removes identity data; the log filter redacts.
8. **Docs:** DATA_PROTECTION.md rows 3, 5 and 7; CONFIGURATION.md for `EXPORT_URI` and
   `EXPORT_PSEUDONYM_SECRET` (already listed as "not used yet"); `make export DATE=…` in the Makefile.

## 4. Phase 9 — what it needs

Deploy workflow (Workload Identity Federation, Artifact Registry, migrate job, Cloud Run service,
health smoke test and automatic rollback), Cloud Run Job + Cloud Scheduler for the nightly export,
Neon database, Secret Manager, `docs/DEPLOYMENT.md` (Compose on a VM and Cloud Run), `docs/RUNBOOK.md`
with a rollback tested once (record the date). **Needs Joel:** a GCP project and billing, a Neon
account, a GitHub remote (the repo has none yet), the public demo URL, and the 2-minute demo video.

## 5. Open items (not tied to a phase)

- Delete the stray folder `C<U+F022>/` in the repo root (a mangled coverage path; never commit it).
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
- **Git Bash crashes here** (`add_item … errno 1`); use PowerShell. PowerShell pipes add a byte-order
  mark: write temporary files with `[IO.File]::WriteAllText(path, text, (New-Object
  Text.UTF8Encoding($false)))`.
- **`uv lock` in the tools image** needs `-e UV_FROZEN=0`, or it silently does nothing.
- **`docker compose build` fails** with a Bake entitlement prompt; use
  `docker build -t graduation-mis:dev .` (the image builds collectstatic, so any vendored CSS/JS with a
  `sourceMappingURL` to a missing file breaks the build; a test guards this).
- **The app container runs `migrate` on start.** Never run `migrate` while it is starting (a race
  crashed it once); restart the container instead.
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

> Read SPEC.md and docs/HANDOVER.md, then start Phase 8 (export and data protection) from §3 of the
> handover.
