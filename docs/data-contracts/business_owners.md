# Data contract: business_owners

- **Entity:** `business_owners`
- **schema_version:** 1
- **Source model:** `livelihoods.BusinessOwner`
- **Path:** `business_owners/dt=YYYY-MM-DD/part-000.parquet` under `EXPORT_URI`
- **Grain:** one row per participant owning a business (1 to 3 per business).

See the [README](README.md) for the rules every contract shares.

| Column | Type | Nullable | Meaning |
|---|---|---|---|
| `programme_id` | string (UUID) | no | Programme the row belongs to; joins to `programmes.programme_id`. |
| `id` | string (UUID) | no | Ownership identifier. |
| `business_id` | string (UUID) | no | Business; joins to `businesses.id`. |
| `participant_key` | string (64 hex) | no | Owner; joins to `participants.participant_key`. |
| `created_at` | timestamp (µs, UTC) | no | When the row was created. |
| `updated_at` | timestamp (µs, UTC) | no | When the row last changed; incremental exports select on this. |
