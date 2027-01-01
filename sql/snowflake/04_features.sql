/*
  What I tried to understand Snowflake. Nothing here is needed for the project, and the practice
  table is gone at the end. The results are from 1 January 2027.
*/
USE ROLE SYSADMIN;
USE WAREHOUSE CARBON_WH;
USE SCHEMA CARBON_CAPITAL.PUBLIC;

-- A clone points to the same stored data, so it costs nothing until one of the two changes
CREATE TABLE LAB_EMISSIONS CLONE CARBON_CAPITAL.MARTS.FACT_EMISSIONS_MONTHLY;   -- 364,980 rows

-- Time Travel: delete a year and bring it back from just before the mistake
DELETE FROM LAB_EMISSIONS WHERE YEAR(MONTH_START) = 2025;                       -- 298,620 rows left
SET mistake = LAST_QUERY_ID();
INSERT INTO LAB_EMISSIONS
SELECT * FROM LAB_EMISSIONS BEFORE (STATEMENT => $mistake) WHERE YEAR(MONTH_START) = 2025;
SELECT COUNT(*), SUM(EMISSIONS_TCO2E) FROM LAB_EMISSIONS;                       -- 364,980 rows, same tonnes

DROP TABLE LAB_EMISSIONS;
UNDROP TABLE LAB_EMISSIONS;
DROP TABLE LAB_EMISSIONS;

-- Speed, on a practice table with 60 million rows in 116 partitions
SELECT SUM(L_EXTENDEDPRICE) FROM SNOWFLAKE_SAMPLE_DATA.TPCH_SF10.LINEITEM;      -- reads all 116
SELECT SUM(L_EXTENDEDPRICE) FROM SNOWFLAKE_SAMPLE_DATA.TPCH_SF10.LINEITEM;      -- result cache, reads 0 bytes

-- The table is sorted by order number and not by date, so a filter on the date still reads all 116
SELECT SUM(L_EXTENDEDPRICE) FROM SNOWFLAKE_SAMPLE_DATA.TPCH_SF10.LINEITEM
WHERE L_SHIPDATE BETWEEN '1995-03-01' AND '1995-03-31';

-- A filter on the order number reads only 3
SELECT SUM(L_EXTENDEDPRICE) FROM SNOWFLAKE_SAMPLE_DATA.TPCH_SF10.LINEITEM
WHERE L_ORDERKEY BETWEEN 1 AND 1000000;
SELECT OPERATOR_STATISTICS:pruning FROM TABLE(GET_QUERY_OPERATOR_STATS(LAST_QUERY_ID()))
WHERE OPERATOR_TYPE = 'TableScan';
