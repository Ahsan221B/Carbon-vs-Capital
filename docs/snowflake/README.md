# Snowflake in pictures

My Snowflake account was a trial that ends around 31 January 2027. I took these pictures on 2 January 2027, so that the work stays visible. The scripts are in [`sql/snowflake/`](../../sql/snowflake), and the reasons are in [ADR 0022](../adr/0022-serving-from-snowflake.md). I replaced the names of my account and my user in the pictures.

![Six queries in a row](snowflake.gif)

## The database

13 tables with the star schema and the metrics, and ten views for the report.

![Tables and views](1_tables_and_views.png)

## Who may do what

The loader creates tables. The reporter reads views and nothing else.

![Privileges on the schema](2_access.png)

## The numbers are the same everywhere

364,980 rows and 17,768,313,252 tonnes, the same as in Databricks and in Power BI.

![Row count and tonnes](3_row_count.png)

![The largest owners](4_largest_owners.png)

## The report can't read a table

![Snowflake refuses a table](5_table_refused.png)

My first try was not refused. Snowflake lets a person use all their roles at the same time, and I am also the administrator of the account. `USE SECONDARY ROLES NONE` turns the other roles off, and then the answer is the error above. The user of Power BI has only this one role.

## Reading only what is needed

The practice table has 60 million rows in 116 partitions and is sorted by order number. A filter on the order number reads three of them.

![3 of 116 partitions](6_partitions.png)

## Bringing deleted rows back

I deleted the year 2025 from a practice copy and restored it from just before the mistake. The log shows the same 66,360 rows both times. Then I dropped the whole copy and brought it back too.

![The log of the practice copy](7_time_travel.png)

## What it used

0.59 of the 20 credits I allowed for the project warehouse.

![Used credits](8_credits.png)
