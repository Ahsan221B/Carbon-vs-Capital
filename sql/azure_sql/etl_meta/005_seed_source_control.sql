/*
  I register every source here. Adding a source means adding a row, not building a pipeline.
  This script can be run again at any time: it updates the settings of a source that already
  exists and never touches its watermark.

  For REST sources the request_query runs against sqldb-research and returns one row per
  request. That is how the company universe drives which identifiers are looked up.

  Each API gets its User-Agent header from Key Vault. SEC insists on a contact email, so it has
  its own secret, and only the two SEC sources use it. Every other API gets a generic name with
  no personal data in it.
  Run this in sqldb-etl-meta.
*/

DECLARE @sources TABLE
(
    source_name VARCHAR(100), source_type VARCHAR(20), load_type VARCHAR(20), run_group VARCHAR(20), priority SMALLINT,
    endpoint_or_path NVARCHAR(1000), sink_folder NVARCHAR(400), watermark_type VARCHAR(20), source_config NVARCHAR(MAX)
);

INSERT INTO @sources VALUES
('research_company_universe', 'sql_table', 'full', 'daily', 10, 'sqldb-research.research.company_universe', 'research_company_universe', 'none',
    (SELECT 'research' AS schema_name, 'company_universe' AS table_name FOR JSON PATH, WITHOUT_ARRAY_WRAPPER)),

('research_portfolio_holdings', 'sql_table', 'full', 'daily', 20, 'sqldb-research.research.portfolio_holdings', 'research_portfolio_holdings', 'none',
    (SELECT 'research' AS schema_name, 'portfolio_holdings' AS table_name FOR JSON PATH, WITHOUT_ARRAY_WRAPPER)),

('climate_trace_usa', 'http_file', 'incremental', 'monthly', 30, 'https://downloads.climatetrace.org/latest/country_packages/co2e_100yr/USA.zip', 'climate_trace', 'release',
    (SELECT 'https://downloads.climatetrace.org/' AS base_url, 'latest/country_packages/co2e_100yr/USA.zip' AS relative_url, 'USA.zip' AS file_name, 'public-user-agent' AS user_agent_secret FOR JSON PATH, WITHOUT_ARRAY_WRAPPER)),

('sec_company_tickers', 'http_file', 'incremental', 'weekly', 40, 'https://www.sec.gov/files/company_tickers_exchange.json', 'sec_company_tickers', 'release',
    (SELECT 'https://www.sec.gov/' AS base_url, 'files/company_tickers_exchange.json' AS relative_url, 'company_tickers.json' AS file_name, 'sec-user-agent' AS user_agent_secret FOR JSON PATH, WITHOUT_ARRAY_WRAPPER)),

('sec_frames', 'rest_api', 'full', 'weekly', 50, 'https://data.sec.gov/api/xbrl/frames', 'sec_frames', 'date',
    (SELECT 'https://data.sec.gov' AS base_url, 'sec-user-agent' AS user_agent_secret, 1 AS wait_seconds,
        N'SELECT CONCAT(''/api/xbrl/frames/us-gaap/'', t.tag, ''/USD/CY{year}'', t.period, ''.json'') AS relative_url, ''GET'' AS method, NULL AS body, CONCAT(t.tag, ''.json'') AS file_name, ''RANGE:2020:2025:1'' AS year_range
FROM (VALUES (''Revenues'', ''''), (''RevenueFromContractWithCustomerExcludingAssessedTax'', ''''), (''RevenueFromContractWithCustomerIncludingAssessedTax'', ''''),
(''RegulatedAndUnregulatedOperatingRevenue'', ''''), (''NetIncomeLoss'', ''''), (''PaymentsToAcquirePropertyPlantAndEquipment'', ''''),
(''Assets'', ''Q4I''), (''Liabilities'', ''Q4I''), (''StockholdersEquity'', ''Q4I'')) AS t (tag, period)' AS request_query
     FOR JSON PATH, WITHOUT_ARRAY_WRAPPER)),

('gleif_lei_records', 'rest_api', 'full', 'weekly', 60, 'https://api.gleif.org/api/v1/lei-records', 'gleif_lei_records', 'date',
    (SELECT 'https://api.gleif.org' AS base_url, 'public-user-agent' AS user_agent_secret, 2 AS wait_seconds,
        N'SELECT CONCAT(''/api/v1/lei-records?page%5Bsize%5D=100&filter%5Blei%5D='', STRING_AGG(CAST(lei AS VARCHAR(MAX)), '','')) AS relative_url, ''GET'' AS method, NULL AS body, CONCAT(''lei_batch_'', batch, ''.json'') AS file_name, NULL AS year_range
FROM (SELECT lei, (ROW_NUMBER() OVER (ORDER BY company_id) - 1) / 100 AS batch FROM research.company_universe WHERE lei IS NOT NULL) AS b GROUP BY batch' AS request_query
     FOR JSON PATH, WITHOUT_ARRAY_WRAPPER)),

('openfigi_mapping', 'rest_api', 'full', 'monthly', 70, 'https://api.openfigi.com/v3/mapping', 'openfigi_mapping', 'date',
    (SELECT 'https://api.openfigi.com' AS base_url, 'public-user-agent' AS user_agent_secret, 3 AS wait_seconds,
        N'SELECT ''/v3/mapping'' AS relative_url, ''POST'' AS method, CONCAT(''['', STRING_AGG(CAST(CONCAT(''{"idType":"TICKER","idValue":"'', REPLACE(ticker, ''-'', ''/''), ''","exchCode":"US"}'') AS VARCHAR(MAX)), '',''), '']'') AS body, CONCAT(''figi_batch_'', batch, ''.json'') AS file_name, NULL AS year_range
FROM (SELECT ticker, (ROW_NUMBER() OVER (ORDER BY company_id) - 1) / 10 AS batch FROM research.company_universe) AS b GROUP BY batch' AS request_query
     FOR JSON PATH, WITHOUT_ARRAY_WRAPPER)),

('price_daily', 'databricks_job', 'incremental', 'daily', 80, 'Databricks job cvc-ingest-prices', 'prices', 'date',
    (SELECT 96732394775833 AS job_id FOR JSON PATH, WITHOUT_ARRAY_WRAPPER));

MERGE etl.source_control AS t
USING @sources AS s ON t.source_name = s.source_name
WHEN MATCHED THEN UPDATE SET
    source_type = s.source_type, load_type = s.load_type, run_group = s.run_group, priority = s.priority, endpoint_or_path = s.endpoint_or_path,
    sink_folder = s.sink_folder, watermark_type = s.watermark_type, source_config = s.source_config, updated_at = SYSUTCDATETIME()
WHEN NOT MATCHED THEN INSERT
    (source_name, source_type, load_type, run_group, priority, endpoint_or_path, sink_folder, watermark_type, source_config)
    VALUES (s.source_name, s.source_type, s.load_type, s.run_group, s.priority, s.endpoint_or_path, s.sink_folder, s.watermark_type, s.source_config);
GO
