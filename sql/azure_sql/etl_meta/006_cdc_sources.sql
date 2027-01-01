/*
  The research tables move from full copies to change data capture. The control table gets a new
  source type, sql_cdc, and the watermark of these sources is a log sequence number (LSN).

  An empty watermark means that the next run makes a full copy. To force a new full copy of one
  table, set its watermark_value to NULL.
  Run this in sqldb-etl-meta. It is safe to run again and never touches a stored LSN.
*/

ALTER TABLE etl.source_control DROP CONSTRAINT IF EXISTS ck_source_control_source_type;
GO

ALTER TABLE etl.source_control ADD CONSTRAINT ck_source_control_source_type
    CHECK (source_type IN ('http_file', 'rest_api', 'sql_table', 'sql_cdc', 'databricks_job'));
GO

DECLARE @tables TABLE (table_name VARCHAR(60), priority SMALLINT);
INSERT INTO @tables VALUES ('company_universe', 10), ('portfolio_holdings', 20), ('analyst_overrides', 25);

MERGE etl.source_control AS t
USING (
    SELECT CONCAT('research_', table_name) AS source_name, priority,
           CONCAT('sqldb-research.research.', table_name) AS endpoint_or_path,
           CONCAT('research_', table_name, '_changes') AS sink_folder,
           (SELECT 'research' AS schema_name, x.table_name AS table_name, CONCAT('research_', x.table_name) AS capture_instance
            FOR JSON PATH, WITHOUT_ARRAY_WRAPPER) AS source_config
    FROM @tables AS x
) AS s ON t.source_name = s.source_name
WHEN MATCHED THEN UPDATE SET
    source_type = 'sql_cdc', load_type = 'incremental', watermark_type = 'lsn', run_group = 'daily', priority = s.priority,
    endpoint_or_path = s.endpoint_or_path, sink_folder = s.sink_folder, source_config = s.source_config, updated_at = SYSUTCDATETIME()
WHEN NOT MATCHED THEN INSERT
    (source_name, source_type, load_type, run_group, priority, endpoint_or_path, sink_folder, watermark_type, source_config)
    VALUES (s.source_name, 'sql_cdc', 'incremental', 'daily', s.priority, s.endpoint_or_path, s.sink_folder, 'lsn', s.source_config);
GO
