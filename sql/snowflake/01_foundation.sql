/*
  Database, schemas, warehouse and the limit for its cost. Run this first, as a user with ACCOUNTADMIN.

  WAREHOUSE_TYPE is written out on purpose. Without it, my trial account created an adaptive
  warehouse, which has no size and no auto suspend, and it ignored both settings without an error.
*/
USE ROLE SYSADMIN;

CREATE DATABASE IF NOT EXISTS CARBON_CAPITAL
    COMMENT = 'Emissions of US plants linked to listed companies';
CREATE SCHEMA IF NOT EXISTS CARBON_CAPITAL.STAGING
    COMMENT = 'Landing area for loads. Nothing reads from here except the load job';
CREATE SCHEMA IF NOT EXISTS CARBON_CAPITAL.MARTS
    DATA_RETENTION_TIME_IN_DAYS = 7
    COMMENT = 'Checked tables and views for reporting';
-- For a schema that already exists. Seven days, so that a mistake on Friday can be undone on Monday
ALTER SCHEMA CARBON_CAPITAL.MARTS SET DATA_RETENTION_TIME_IN_DAYS = 7;

CREATE WAREHOUSE IF NOT EXISTS CARBON_WH
    WAREHOUSE_TYPE = 'STANDARD'
    WAREHOUSE_SIZE = 'XSMALL'
    AUTO_SUSPEND = 60
    AUTO_RESUME = TRUE
    INITIALLY_SUSPENDED = TRUE
    COMMENT = 'Loads and reports of Carbon vs. Capital';

USE ROLE ACCOUNTADMIN;

-- The count never starts again, so 20 credits is the limit for the whole project
CREATE RESOURCE MONITOR IF NOT EXISTS CARBON_MONITOR WITH
    CREDIT_QUOTA = 20
    FREQUENCY = NEVER
    START_TIMESTAMP = IMMEDIATELY
    TRIGGERS ON 75 PERCENT DO NOTIFY
             ON 100 PERCENT DO SUSPEND_IMMEDIATE;

ALTER WAREHOUSE CARBON_WH SET RESOURCE_MONITOR = CARBON_MONITOR;
-- The warehouse that comes with the account
ALTER WAREHOUSE COMPUTE_WH SET RESOURCE_MONITOR = CARBON_MONITOR AUTO_SUSPEND = 60;
