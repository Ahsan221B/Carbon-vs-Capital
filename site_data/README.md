# Data of the website

The website in `site/` reads one file, `site/data.json`. These two scripts build it.

1. Run `export_views.py` as a notebook in Databricks. It reads the reporting views in Snowflake with the login of the report, which can only read.
2. Decode the result (base64, then gzip) and save it here as `export.json`. Git ignores this file.
3. Run `npm install` and `node build.mjs`.
4. Run `python3 tests/unit/test_site_data.py` from the main folder.

Map shapes come from the US Census Bureau through [us-atlas](https://github.com/topojson/us-atlas).
