# Data contract: savings_entries

- **Entity:** `savings_entries`
- **schema_version:** 1
- **Source model:** `livelihoods.SavingsEntry`
- **Path:** `savings_entries/dt=YYYY-MM-DD/part-000.parquet` under `EXPORT_URI`
- **Grain:** one row per saving, loan or repayment in a savings group ledger.

See the [README](README.md) for the rules every contract shares.

| Column | Type | Nullable | Meaning |
|---|---|---|---|
| `programme_id` | string (UUID) | no | Programme the row belongs to; joins to `programmes.programme_id`. |
| `id` | string (UUID) | no | Entry identifier. |
| `group_id` | string (UUID) | no | Savings group; joins to `savings_groups.id`. |
| `participant_key` | string (64 hex) | no | Member the entry belongs to; joins to `participants.participant_key`. |
| `entry_type` | string | no | `saving`, `loan_issued` or `loan_repaid`. |
| `amount` | decimal(14,2) | no | Amount in the programme currency; always above zero. |
| `entry_date` | date | no | Date of the entry. |
| `created_at` | timestamp (µs, UTC) | no | When the row was created. |
| `updated_at` | timestamp (µs, UTC) | no | When the row last changed; incremental exports select on this. |
