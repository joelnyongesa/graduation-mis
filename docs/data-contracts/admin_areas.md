# Data contract: admin_areas

- **Entity:** `admin_areas`
- **schema_version:** 1
- **Source model:** `core.AdminArea`
- **Path:** `admin_areas/dt=YYYY-MM-DD/part-000.parquet` under `EXPORT_URI`
- **Grain:** one row per node of a programme geography tree.

See the [README](README.md) for the rules every contract shares.

| Column | Type | Nullable | Meaning |
|---|---|---|---|
| `programme_id` | string (UUID) | no | Programme the row belongs to; joins to `programmes.programme_id`. |
| `id` | string (UUID) | no | Area identifier. |
| `parent_id` | string (UUID) | yes | Parent area; null at the top level. |
| `level` | int32 | no | 0-based depth; its name is `programmes.admin_level_names[level]`. |
| `name` | string | no | Area name. |
| `code` | string | no | Area code, unique within the programme. |
| `created_at` | timestamp (µs, UTC) | no | When the row was created. |
| `updated_at` | timestamp (µs, UTC) | no | When the row last changed; incremental exports select on this. |
