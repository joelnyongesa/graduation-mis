# Data contract: participants

- **Entity:** `participants`
- **schema_version:** 1
- **Source model:** `participants.Participant`
- **Path:** `participants/dt=YYYY-MM-DD/part-000.parquet` under `EXPORT_URI`
- **Grain:** one row per participant, identified only by `participant_key`.

See the [README](README.md) for the rules every contract shares.

| Column | Type | Nullable | Meaning |
|---|---|---|---|
| `programme_id` | string (UUID) | no | Programme the row belongs to; joins to `programmes.programme_id`. |
| `participant_key` | string (64 hex) | no | Pseudonymous key: HMAC-SHA256 of the participant UUID with `EXPORT_PSEUDONYM_SECRET`. The same in every entity and every run. Replaces the UUID and the participant code. |
| `household_id` | string (UUID) | no | Household; joins to `households.id`. |
| `cohort_id` | string (UUID) | no | Cohort; joins to `cohorts.id`. |
| `sex` | string | no | `female`, `male` or `other`. |
| `year_of_birth` | int32 | no | Year of birth (never the full date). |
| `status` | string | no | `enrolled`, `active`, `graduated` or `exited`. |
| `exit_reason` | string | no | `consent_withdrawn`, `moved_away`, `deceased`, `voluntary` or `other`; empty unless `status` is `exited`. |
| `anonymised_at` | timestamp (µs, UTC) | yes | When names and identity data were removed; null if not anonymised. |
| `created_at` | timestamp (µs, UTC) | no | When the row was created. |
| `updated_at` | timestamp (µs, UTC) | no | When the row last changed; incremental exports select on this. |
