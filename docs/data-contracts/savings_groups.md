# Data contract: savings_groups

- **Entity:** `savings_groups`
- **schema_version:** 1
- **Source model:** `livelihoods.SavingsGroup`
- **Path:** `savings_groups/dt=YYYY-MM-DD/part-000.parquet` under `EXPORT_URI`
- **Grain:** one row per Business Savings Group (BSG).

See the [README](README.md) for the rules every contract shares.

| Column | Type | Nullable | Meaning |
|---|---|---|---|
| `programme_id` | string (UUID) | no | Programme the row belongs to; joins to `programmes.programme_id`. |
| `id` | string (UUID) | no | Savings group identifier. |
| `area_id` | string (UUID) | no | Area the group meets in; joins to `admin_areas.id`. |
| `formed_on` | date | no | When the group was formed. |
| `created_at` | timestamp (µs, UTC) | no | When the row was created. |
| `updated_at` | timestamp (µs, UTC) | no | When the row last changed; incremental exports select on this. |

The group code and name are not exported. Codes share the participant code format, so a group code
can equal a participant's code. Join on `id`.
