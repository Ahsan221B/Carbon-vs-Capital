/*
  Some sources need many requests in one run, for example one SEC file per concept and year.
  ADF has no simple way to add up row counts across a loop, so the pipeline collects them in
  an array and I add them up here. The rest of the procedure is unchanged: the audit row and
  the watermark are still written in one transaction, and the watermark only moves on success.

  I also changed usp_start_run. When someone cancels a run in ADF, no activity is left to close
  its audit row, so it would say running forever. The master pipeline never runs twice at the
  same time, so when a source starts again, any older open row for it is marked as failed.
*/

CREATE OR ALTER PROCEDURE etl.usp_start_run
    @pipeline_run_id VARCHAR(64),
    @master_run_id   VARCHAR(64) = NULL,
    @pipeline_name   VARCHAR(200),
    @source_id       INT
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    BEGIN TRANSACTION;

    UPDATE etl.pipeline_run_audit
    SET status        = 'failed',
        ended_at      = SYSUTCDATETIME(),
        error_message = 'Abandoned: the run was cancelled or stopped before it could report back.'
    WHERE source_id = @source_id
      AND status = 'running'
      AND pipeline_run_id <> @pipeline_run_id;

    INSERT INTO etl.pipeline_run_audit (pipeline_run_id, master_run_id, pipeline_name, source_id, watermark_before)
    SELECT @pipeline_run_id, @master_run_id, @pipeline_name, sc.source_id, sc.watermark_value
    FROM etl.source_control AS sc
    WHERE sc.source_id = @source_id;

    IF @@ROWCOUNT = 0
        THROW 50001, 'usp_start_run: unknown source_id.', 1;

    UPDATE etl.source_control
    SET last_run_status = 'running',
        updated_at      = SYSUTCDATETIME()
    WHERE source_id = @source_id;

    COMMIT TRANSACTION;
END;
GO

CREATE OR ALTER PROCEDURE etl.usp_finish_run
    @pipeline_run_id VARCHAR(64),
    @status          VARCHAR(20),
    @rows_read       BIGINT         = NULL,
    @rows_written    BIGINT         = NULL,
    @new_watermark   NVARCHAR(200)  = NULL,
    @error_message   NVARCHAR(MAX)  = NULL,
    @rows_json       NVARCHAR(MAX)  = NULL
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    IF @status NOT IN ('succeeded', 'failed')
        THROW 50002, 'usp_finish_run: status must be succeeded or failed.', 1;

    IF @rows_json IS NOT NULL
        SELECT @rows_read = SUM(CAST([value] AS BIGINT)), @rows_written = SUM(CAST([value] AS BIGINT))
        FROM OPENJSON(@rows_json);

    DECLARE @source_id INT;

    BEGIN TRANSACTION;

    SELECT @source_id = source_id
    FROM etl.pipeline_run_audit WITH (UPDLOCK)
    WHERE pipeline_run_id = @pipeline_run_id
      AND status = 'running';

    IF @source_id IS NULL
        THROW 50003, 'usp_finish_run: no running audit row for this pipeline_run_id.', 1;

    UPDATE etl.pipeline_run_audit
    SET status          = @status,
        ended_at        = SYSUTCDATETIME(),
        rows_read       = @rows_read,
        rows_written    = @rows_written,
        watermark_after = CASE WHEN @status = 'succeeded' THEN COALESCE(@new_watermark, watermark_before) ELSE watermark_before END,
        error_message   = LEFT(@error_message, 4000)
    WHERE pipeline_run_id = @pipeline_run_id;

    IF @status = 'succeeded'
        UPDATE etl.source_control
        SET watermark_value = COALESCE(@new_watermark, watermark_value),
            last_run_status = 'succeeded',
            last_success_at = SYSUTCDATETIME(),
            updated_at      = SYSUTCDATETIME()
        WHERE source_id = @source_id;
    ELSE
        UPDATE etl.source_control
        SET last_run_status = 'failed',
            updated_at      = SYSUTCDATETIME()
        WHERE source_id = @source_id;

    COMMIT TRANSACTION;
END;
GO
