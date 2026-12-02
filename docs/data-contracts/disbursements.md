# Data contract: disbursements

- **Entity:** `disbursements`
- **schema_version:** 1
- **Source model:** `livelihoods.Disbursement`
- **Path:** `disbursements/dt=YYYY-MM-DD/part-000.parquet` under `EXPORT_URI`
- **Grain:** one row per seed-capital tranche recorded against a business.

See the [README](README.md) for the rules every contract shares.

| Column | Type | Nullable | Meaning |
|---|---|---|---|
| `programme_id` | string (UUID) | no | Programme the row belongs to; joins to `programmes.programme_id`. |
| `id` | string (UUID) | no | Disbursement identifier. |
| `business_id` | string (UUID) | no | Business; joins to `businesses.id`. |
| `tranche_number` | int32 | no | 1, 2, …; unique per business. |
| `amount` | decimal(14,2) | no | Amount in the programme currency; always above zero. |
| `disbursed_on` | date | no | Date of the disbursement. Who recorded it is not exported. |
| `created_at` | timestamp (µs, UTC) | no | When the row was created. |
| `updated_at` | timestamp (µs, UTC) | no | When the row last changed; incremental exports select on this. |
