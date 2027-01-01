/*
  I switch on change data capture for the three research tables (ADR 0016).

  Azure SQL reads the transaction log every 20 seconds and copies each change into a change
  table in the cdc schema. That only happens while the database is awake. It wakes up when
  someone connects and stays awake for at least 15 minutes after the last query, so an edit is
  captured long before the database pauses again.

  Changes are normally thrown away after 3 days. My triggers are often stopped for longer, so I
  keep 30 days. The value is in minutes.

  Data Factory reads the change tables through db_datareader, so role_name can stay empty.
  This runs in sqldb-research as db_owner, and it is safe to run again.
*/

IF (SELECT is_cdc_enabled FROM sys.databases WHERE name = DB_NAME()) = 0
    EXEC sys.sp_cdc_enable_db;
GO

DECLARE @table SYSNAME;
DECLARE tables CURSOR LOCAL FAST_FORWARD FOR
    SELECT t.name
    FROM sys.tables AS t
    WHERE t.schema_id = SCHEMA_ID('research')
      AND t.name IN ('company_universe', 'portfolio_holdings', 'analyst_overrides')
      AND t.is_tracked_by_cdc = 0;
OPEN tables;
FETCH NEXT FROM tables INTO @table;
WHILE @@FETCH_STATUS = 0
BEGIN
    EXEC sys.sp_cdc_enable_table
        @source_schema = N'research',
        @source_name   = @table,
        @role_name     = NULL,
        @supports_net_changes = 0;
    FETCH NEXT FROM tables INTO @table;
END;
CLOSE tables;
DEALLOCATE tables;
GO

EXEC sys.sp_cdc_change_job @job_type = N'cleanup', @retention = 43200;
GO
