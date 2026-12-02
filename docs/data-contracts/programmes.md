# Data contract: programmes

- **Entity:** `programmes`
- **schema_version:** 1
- **Source model:** `core.Programme`
- **Path:** `programmes/dt=YYYY-MM-DD/part-000.parquet` under `EXPORT_URI`
- **Grain:** one row per programme.

See the [README](README.md) for the rules every contract shares.

| Column | Type | Nullable | Meaning |
|---|---|---|---|
| `programme_id` | string (UUID) | no | Programme the row belongs to; joins to `programmes.programme_id`. |
| `code` | string | no | Unique programme code, e.g. `KEN-GRAD`. |
| `name` | string | no | Programme name. |
| `short_name` | string | no | Short name for menus; empty when not set. |
| `country_code` | string | no | ISO 3166-1 alpha-2 country code. |
| `currency` | string | no | ISO 4217 currency of every money column in this programme. |
| `timezone` | string | no | IANA time zone used for display. |
| `admin_level_names` | list of string | no | Geography levels from the top down, e.g. County, Sub-county, Ward, Village. |
| `eligibility_threshold` | int32 | yes | Minimum eligibility score to enrol; null means no threshold. |
| `seed_capital_tranches` | int32 | no | Planned number of seed-capital tranches per business. |
| `seed_capital_tranche_amount` | decimal(14,2) | yes | Planned amount per tranche. |
| `is_active` | bool | no | Whether the programme is active. |
| `created_at` | timestamp (µs, UTC) | no | When the row was created. |
| `updated_at` | timestamp (µs, UTC) | no | When the row last changed; incremental exports select on this. |
