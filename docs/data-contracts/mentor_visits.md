# Data contract: mentor_visits

- **Entity:** `mentor_visits`
- **schema_version:** 1
- **Source model:** `monitoring.MentorVisit`
- **Path:** `mentor_visits/dt=YYYY-MM-DD/part-000.parquet` under `EXPORT_URI`
- **Grain:** one row per mentor visit to a business (at most one per business per day).

See the [README](README.md) for the rules every contract shares.

| Column | Type | Nullable | Meaning |
|---|---|---|---|
| `programme_id` | string (UUID) | no | Programme the row belongs to; joins to `programmes.programme_id`. |
| `id` | string (UUID) | no | Visit identifier. |
| `business_id` | string (UUID) | no | Business visited; joins to `businesses.id`. |
| `visited_on` | date | no | Date of the visit. |
| `checklist` | string (JSON) | no | Checklist answers as a JSON object of item to true/false, keys sorted. Free-text notes and the mentor are not exported. |
| `source` | string | no | Where the visit was recorded, `web` or `kobo`. |
| `created_at` | timestamp (µs, UTC) | no | When the row was created. |
| `updated_at` | timestamp (µs, UTC) | no | When the row last changed; incremental exports select on this. |
