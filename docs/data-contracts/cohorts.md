# Data contract: cohorts

- **Entity:** `cohorts`
- **schema_version:** 1
- **Source model:** `participants.Cohort`
- **Path:** `cohorts/dt=YYYY-MM-DD/part-000.parquet` under `EXPORT_URI`
- **Grain:** one row per cohort.

See the [README](README.md) for the rules every contract shares.

| Column | Type | Nullable | Meaning |
|---|---|---|---|
| `programme_id` | string (UUID) | no | Programme the row belongs to; joins to `programmes.programme_id`. |
| `id` | string (UUID) | no | Cohort identifier. |
| `name` | string | no | Cohort name. |
| `start_date` | date | no | First day of the cohort. |
| `end_date` | date | no | Last day of the cohort; always after `start_date`. |
| `created_at` | timestamp (µs, UTC) | no | When the row was created. |
| `updated_at` | timestamp (µs, UTC) | no | When the row last changed; incremental exports select on this. |
