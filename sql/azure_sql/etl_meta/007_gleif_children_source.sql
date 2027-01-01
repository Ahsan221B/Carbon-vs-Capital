/*
  New source: every legal entity that my companies consolidate, from GLEIF. The matching in Phase 4
  needs it to link subsidiaries to their listed parent (ADR 0018).

  A Databricks job fetches it, like the prices. It makes about a hundred small calls, and Data
  Factory bills each copy for at least a minute, so a loop there would cost more and take longer.
  The families change slowly, so once a month is enough.
  Run this in sqldb-etl-meta. It is safe to run again and never touches the watermark.
*/

MERGE etl.source_control AS t
USING (
    SELECT 'gleif_children' AS source_name, 'Databricks job cvc-ingest-gleif-children' AS endpoint_or_path,
           (SELECT 72580136596757 AS job_id FOR JSON PATH, WITHOUT_ARRAY_WRAPPER) AS source_config
) AS s ON t.source_name = s.source_name
WHEN MATCHED THEN UPDATE SET
    source_type = 'databricks_job', load_type = 'full', run_group = 'monthly', priority = 65, watermark_type = 'date',
    endpoint_or_path = s.endpoint_or_path, sink_folder = 'gleif_children', source_config = s.source_config, updated_at = SYSUTCDATETIME()
WHEN NOT MATCHED THEN INSERT
    (source_name, source_type, load_type, run_group, priority, endpoint_or_path, sink_folder, watermark_type, source_config)
    VALUES (s.source_name, 'databricks_job', 'full', 'monthly', 65, s.endpoint_or_path, 'gleif_children', 'date', s.source_config);
GO
