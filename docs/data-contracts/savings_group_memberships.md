# Data contract: savings_group_memberships

- **Entity:** `savings_group_memberships`
- **schema_version:** 1
- **Source model:** `livelihoods.SavingsGroupMembership`
- **Path:** `savings_group_memberships/dt=YYYY-MM-DD/part-000.parquet` under `EXPORT_URI`
- **Grain:** one row per membership of a savings group.

See the [README](README.md) for the rules every contract shares.

| Column | Type | Nullable | Meaning |
|---|---|---|---|
| `programme_id` | string (UUID) | no | Programme the row belongs to; joins to `programmes.programme_id`. |
| `id` | string (UUID) | no | Membership identifier. |
| `group_id` | string (UUID) | no | Savings group; joins to `savings_groups.id`. |
| `participant_key` | string (64 hex) | no | Member; joins to `participants.participant_key`. |
| `joined_on` | date | no | When the member joined. |
| `left_on` | date | yes | When the member left; null while still a member. |
| `created_at` | timestamp (µs, UTC) | no | When the row was created. |
| `updated_at` | timestamp (µs, UTC) | no | When the row last changed; incremental exports select on this. |
