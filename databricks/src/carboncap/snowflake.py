"""Everything about the copy of gold in Snowflake that can be tested without an account (ADR 0002)."""

from __future__ import annotations

from dataclasses import dataclass

DATABASE, STAGING, MARTS = "CARBON_CAPITAL", "STAGING", "MARTS"
WAREHOUSE, LOADER_ROLE, LOADER_USER = "CARBON_WH", "CARBON_LOADER", "CARBON_LOADER_SVC"

# The keys of ADR 0019. The order is the order of loading, so a fact never arrives before its dimension
TABLES: dict[str, list[str]] = {
    "dim_date": ["date_key"],
    "dim_sector": ["sector_key"],
    "dim_country": ["country_key"],
    "dim_facility": ["facility_key"],
    "dim_company": ["company_key"],
    "ownership_deal": ["facility_key", "company_id"],
    "fact_emissions_monthly": ["facility_key", "company_id", "date_key"],
    "fact_company_financials_annual": ["company_id", "fiscal_year"],
    "fact_price_daily": ["company_id", "date_key"],
    "fact_portfolio_holdings": ["portfolio_code", "company_id", "date_key"],
    "metric_company_carbon_annual": ["company_id", "year"],
    "metric_portfolio_carbon": ["portfolio_code", "date_key", "year"],
    "metric_price_performance": ["company_id", "date_key"],
}

TYPES = {
    "string": "VARCHAR", "int": "NUMBER(10,0)", "bigint": "NUMBER(19,0)", "double": "FLOAT",
    "boolean": "BOOLEAN", "date": "DATE", "timestamp": "TIMESTAMP_NTZ",
}


# Which version of each gold table is in Snowflake. It is written in the same transaction as the data
PROGRESS = f"{DATABASE}.{STAGING}.LOAD_PROGRESS"
PROGRESS_SQL = (
    f"CREATE TABLE IF NOT EXISTS {PROGRESS} "
    "(TABLE_NAME VARCHAR NOT NULL PRIMARY KEY, GOLD_VERSION NUMBER(19,0) NOT NULL, LOADED_AT TIMESTAMP_NTZ NOT NULL)"
)


@dataclass(frozen=True)
class Check:
    """One number that has to be the same in gold and in Snowflake."""

    name: str
    table: str
    expression: str
    tolerance: float = 0.0


CHECKS = [Check(f"rows of {t}", t, "COUNT(*)") for t in TABLES] + [
    Check("emissions", "fact_emissions_monthly", "SUM(emissions_tco2e)"),
    Check("reported emissions", "fact_emissions_monthly", "SUM(emissions_reported_tco2e)"),
    Check("assumed emissions", "fact_emissions_monthly", "SUM(emissions_assumed_tco2e)"),
    # Sums of floating point numbers depend on the order of the rows, so these get a tiny tolerance
    Check("revenue", "fact_company_financials_annual", "SUM(revenue_usd)", 1e-9),
    Check("adjusted close", "fact_price_daily", "SUM(adj_close)", 1e-9),
]


def full_name(schema: str, table: str) -> str:
    return f"{DATABASE}.{schema}.{table.upper()}"


def column_type(kind: str) -> str:
    """The Snowflake type for a Spark type. An unknown type is an error and never a silent text column."""
    if kind.startswith("decimal("):
        return kind.replace("decimal", "NUMBER", 1)
    if kind not in TYPES:
        raise ValueError(f"No Snowflake type for {kind}")
    return TYPES[kind]


def create_sql(schema: str, table: str, columns: list[tuple[str, str]], keys: list[str]) -> str:
    """CREATE TABLE for one gold table. Snowflake doesn't enforce a primary key, but tools can read it."""
    missing = set(keys) - {c for c, _ in columns}
    if missing:
        raise ValueError(f"{table} has no column {sorted(missing)}")
    lines = [f"    {c.upper()} {column_type(t)}{' NOT NULL' if c in keys else ''}" for c, t in columns]
    lines.append(f"    PRIMARY KEY ({', '.join(k.upper() for k in keys)})")
    kind = "TRANSIENT TABLE" if schema == STAGING else "TABLE"  # staging can be filled again, so it needs no recovery
    return f"CREATE {kind} IF NOT EXISTS {full_name(schema, table)} (\n" + ",\n".join(lines) + "\n)"


def _same_key(keys: list[str]) -> str:
    return " AND ".join(f"t.{k.upper()} = s.{k.upper()}" for k in keys)


def merge_sql(table: str, columns: list[str], keys: list[str]) -> str:
    """Insert new rows and update changed ones. A row with the same hash is left alone, so a rerun changes nothing."""
    names = [c.upper() for c in columns]
    updates = ", ".join(f"{c} = s.{c}" for c in names if c not in {k.upper() for k in keys})
    return (
        f"MERGE INTO {full_name(MARTS, table)} AS t\nUSING {full_name(STAGING, table)} AS s\nON {_same_key(keys)}\n"
        f"WHEN MATCHED AND t._ROW_HASH <> s._ROW_HASH THEN UPDATE SET {updates}\n"
        f"WHEN NOT MATCHED THEN INSERT ({', '.join(names)}) VALUES ({', '.join('s.' + c for c in names)})"
    )


def delete_sql(table: str, keys: list[str]) -> str:
    """Remove rows that gold no longer has. MERGE in Snowflake can't do this, because it only looks at rows of the source."""
    return (
        f"DELETE FROM {full_name(MARTS, table)} AS t\n"
        f"WHERE NOT EXISTS (SELECT 1 FROM {full_name(STAGING, table)} AS s WHERE {_same_key(keys)})"
    )


def load_statements(table: str, columns: list[str], keys: list[str], staged_rows: int) -> list[str]:
    """One transaction per table, so a reader sees the old state or the new one and nothing in between.

    An empty staging table would delete everything, and it is far more likely a mistake than the truth.
    """
    if staged_rows <= 0:
        raise ValueError(f"Staging for {table} is empty, so I don't touch MARTS")
    return ["BEGIN", delete_sql(table, keys), merge_sql(table, columns, keys), "COMMIT"]


def progress_sql() -> str:
    """Remember the loaded version. The name and the version are bound as parameters."""
    return (
        f"MERGE INTO {PROGRESS} AS t USING (SELECT %s AS TABLE_NAME, %s AS GOLD_VERSION) AS s ON t.TABLE_NAME = s.TABLE_NAME\n"
        "WHEN MATCHED THEN UPDATE SET GOLD_VERSION = s.GOLD_VERSION, LOADED_AT = SYSDATE()\n"
        "WHEN NOT MATCHED THEN INSERT (TABLE_NAME, GOLD_VERSION, LOADED_AT) VALUES (s.TABLE_NAME, s.GOLD_VERSION, SYSDATE())"
    )


def check_sql(check: Check, place: str) -> str:
    return f"SELECT {check.expression} FROM {place}"


def agrees(check: Check, gold, snowflake) -> bool:
    if gold is None or snowflake is None:
        return False
    if check.tolerance == 0:
        return gold == snowflake
    return abs(float(gold) - float(snowflake)) <= check.tolerance * max(abs(float(gold)), 1.0)


def key_body(pem: str) -> str:
    """The Spark connector wants the private key without its first and last line and without line breaks."""
    body = "".join(line.strip() for line in pem.strip().splitlines() if not line.startswith("-----"))
    if "ENCRYPTED" in pem or not body:
        raise ValueError("I need an unencrypted private key in PKCS8 format")
    return body
