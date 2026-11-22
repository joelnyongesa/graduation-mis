## What / Why

<!-- What does this change do, and why is it needed? One concern per PR. Link the issue or phase. -->

## Screenshots (UI changes)

<!-- Before/after screenshots, including a narrow mobile width. Write "n/a" if no UI change. -->

## Test evidence

<!-- Paste the output of `make check` (lint, type-check, migrations check, tests). -->

```
paste make check output here
```

## Docs updated

- [ ] Yes — which files:
- [ ] No — not needed because:

## Migration

- [ ] No migration
- [ ] Yes — backward compatible with the previous release (expand → migrate → contract)? Explain:

## Rollback note

<!-- How to undo this if it goes wrong (e.g. route traffic to the previous Cloud Run revision; any data steps). -->

## Checklist

- [ ] Behaviour matches `SPEC.md`; any deviation is recorded in an ADR
- [ ] `make check` passes locally and in CI
- [ ] Required tests for this area exist (`SPEC.md` §11)
- [ ] No PII in logs, URLs, exports or fixtures; synthetic data only
- [ ] Docs and `CHANGELOG.md` updated
- [ ] Migrations are backward compatible
- [ ] No secrets, `.env` files or keys committed
