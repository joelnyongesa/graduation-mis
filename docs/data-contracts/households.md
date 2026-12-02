# Data contract: households

- **Entity:** `households`
- **schema_version:** 1
- **Source model:** `participants.Household`
- **Path:** `households/dt=YYYY-MM-DD/part-000.parquet` under `EXPORT_URI`
- **Grain:** one row per household.

See the [README](README.md) for the rules every contract shares.

| Column | Type | Nullable | Meaning |
|---|---|---|---|
| `programme_id` | string (UUID) | no | Programme the row belongs to; joins to `programmes.programme_id`. |
| `id` | string (UUID) | no | Household identifier. |
| `area_id` | string (UUID) | no | Lowest-level area the household lives in; joins to `admin_areas.id`. |
| `size` | int32 | no | Number of people in the household. |
| `eligibility_score` | int32 | no | Targeting score computed from the eligibility answers. The answers themselves are not exported. |
| `created_at` | timestamp (µs, UTC) | no | When the row was created. |
| `updated_at` | timestamp (µs, UTC) | no | When the row last changed; incremental exports select on this. |

The household code is not exported: it usually carries the same number as the participant's code
(`KEN-2026-000123` for both), so it would identify the participant. Join on `id`.
