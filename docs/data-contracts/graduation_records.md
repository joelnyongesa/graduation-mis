# Data contract: graduation_records

- **Entity:** `graduation_records`
- **schema_version:** 1
- **Source model:** `monitoring.GraduationRecord`
- **Path:** `graduation_records/dt=YYYY-MM-DD/part-000.parquet` under `EXPORT_URI`
- **Grain:** one row per graduated household.

See the [README](README.md) for the rules every contract shares.

| Column | Type | Nullable | Meaning |
|---|---|---|---|
| `programme_id` | string (UUID) | no | Programme the row belongs to; joins to `programmes.programme_id`. |
| `id` | string (UUID) | no | Record identifier. |
| `household_id` | string (UUID) | no | Household that graduated; joins to `households.id`. |
| `graduated_at` | timestamp (µs, UTC) | no | When graduation was applied. Who triggered it is not exported. |
| `result` | string (JSON) | no | Snapshot of the graduation engine result: each criterion, pass or fail, and the observed household value. Keys sorted. |
| `created_at` | timestamp (µs, UTC) | no | When the row was created. |
| `updated_at` | timestamp (µs, UTC) | no | When the row last changed; incremental exports select on this. |
