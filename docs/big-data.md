# Big data and warehouse path
The operational schema is OLTP. `analytics/etl.py` adds a batch layer:
- `manage.py etl` writes a daily KPI snapshot per school into `analytics_snapshots` (history for trends).
- `manage.py export-facts <folder>` exports star-schema style CSV facts (`fact_attendance`, grades, payments, ...) with `school_id` / `academic_year_id` keys for loading into a warehouse (BigQuery, Redshift, Snowflake) or a lake.
Scale-out path: logical replica of PostgreSQL -> columnar warehouse; nightly ETL via scheduler; BI tools (Power BI, Metabase) can read the same facts. Dashboards here read live data through cached aggregate queries; at larger volumes switch the dashboard builders to read pre-aggregated tables.
