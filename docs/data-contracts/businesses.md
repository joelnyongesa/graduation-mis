# Data contract: businesses

- **Entity:** `businesses`
- **schema_version:** 1
- **Source model:** `livelihoods.Business`
- **Path:** `businesses/dt=YYYY-MM-DD/part-000.parquet` under `EXPORT_URI`
- **Grain:** one row per business.

See the [README](README.md) for the rules every contract shares.

| Column | Type | Nullable | Meaning |
|---|---|---|---|
| `programme_id` | string (UUID) | no | Programme the row belongs to; joins to `programmes.programme_id`. |
| `id` | string (UUID) | no | Business identifier. |
| `type` | string | no | `retail`, `livestock`, `agriculture`, `services` or `other`. |
| `start_date` | date | no | When the business started. |
| `status` | string | no | `active`, `struggling` or `closed`. |
| `status_changed_on` | date | yes | When the status last changed; null if never. |
| `created_at` | timestamp (µs, UTC) | no | When the row was created. |
| `updated_at` | timestamp (µs, UTC) | no | When the row last changed; incremental exports select on this. |

The business code and name are not exported. Codes share the participant code format (the first
business is often `KEN-2026-000001`, like its owner), and names often contain a person's name.
Join on `id`.
