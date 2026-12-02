# Data contract: outcome_surveys

- **Entity:** `outcome_surveys`
- **schema_version:** 1
- **Source model:** `monitoring.OutcomeSurvey`
- **Path:** `outcome_surveys/dt=YYYY-MM-DD/part-000.parquet` under `EXPORT_URI`
- **Grain:** one row per household per survey round.

See the [README](README.md) for the rules every contract shares.

| Column | Type | Nullable | Meaning |
|---|---|---|---|
| `programme_id` | string (UUID) | no | Programme the row belongs to; joins to `programmes.programme_id`. |
| `id` | string (UUID) | no | Survey identifier. |
| `household_id` | string (UUID) | no | Household surveyed; joins to `households.id`. |
| `round` | string | no | `baseline`, `midline` or `endline`; unique per household. |
| `conducted_on` | date | no | Date of the survey. |
| `monthly_income` | decimal(14,2) | no | Household monthly income, programme currency. |
| `monthly_savings` | decimal(14,2) | no | Household monthly savings, programme currency. |
| `asset_value` | decimal(14,2) | no | Value of household assets, programme currency. |
| `food_secure` | bool | no | Whether the household is food secure. |
| `children_in_school` | bool | yes | Whether school-age children attend school; null when not applicable. |
| `created_at` | timestamp (µs, UTC) | no | When the row was created. |
| `updated_at` | timestamp (µs, UTC) | no | When the row last changed; incremental exports select on this. |
