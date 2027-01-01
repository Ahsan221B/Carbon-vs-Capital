"""From silver tables to matches and attributed emissions, and back to silver tables.

matching.py and attribution.py only know plain Python. This module does the reading and the
shaping around them, so the job notebook stays short.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import asdict

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from .attribution import Attribution, attribute
from .matching import Company, KnownName, Matcher, Owner, match_all
from .ownership import majority_parents, read_owners, sole_unknown_parents
from .quality import Rule

# These subsectors are regions and not plants, so Climate TRACE has no owners for them (ADR 0005)
WITHOUT_OWNERS = ["oil-and-gas-production", "oil-and-gas-transport"]

MATCH_SCHEMA = """
    owner_key string, owner_name string, company_id int, method string, score double, tier string, status string,
    matched_name string, runner_up_company_id int, runner_up_score double, matcher_version string,
    automatic_company_id int, automatic_method string, automatic_status string, facilities int
"""
ATTRIBUTION_SCHEMA = """
    source_id bigint, company_id int, share_reported double, share_assumed double, share_total double, basis string,
    routes int, was_scaled boolean, holder_key string, attribution_version string
"""


def resolve(
    ownership: Iterable[dict], companies: Iterable[dict], children: Iterable[dict], overrides: Iterable[dict],
) -> tuple[list[dict], list[dict]]:
    """Run the whole matching and the attribution. Rows in, rows out."""
    owners, chains = read_owners(ownership)
    overrides = list(overrides)
    # Only the source decides which words are common. An owner that exists just in an override must
    # not change the score of anybody else, so its name stays out of this list.
    corpus = [o.owner_name for o in owners]
    # An analyst can decide about an owner before it shows up in a package, or after it left
    known = {o.owner_key for o in owners}
    owners += [Owner(o["owner_entity_id"], o["owner_name"]) for o in overrides if o["owner_entity_id"] not in known]
    companies = [Company(c["company_id"], c["company_name"], c["ticker"], c["lei"], c["permid"]) for c in companies]
    company_of_lei = {c.lei: c.company_id for c in companies if c.lei}
    family = [
        KnownName(company_of_lei[c["parent_lei"]], c["legal_name"], c["lei"], "gleif_child")
        for c in sorted(children, key=lambda c: (c["parent_lei"], c["lei"])) if c["parent_lei"] in company_of_lei
    ]
    matcher = Matcher(companies, family, corpus)
    matches = match_all(owners, matcher, overrides, majority_parents(chains), sole_unknown_parents(chains))
    plants = defaultdict(set)
    for chain in chains:
        for key in chain.owners:
            plants[key].add(chain.source_id)
    matches = [{**m, "facilities": len(plants[m["owner_key"]])} for m in matches]
    accepted = {m["owner_key"]: m["company_id"] for m in matches if m["status"] == "accepted"}
    not_listed = {o["owner_entity_id"] for o in overrides if o["decision"] == "no_match"}
    return matches, [asdict(a) for a in attribute(chains, accepted, not_listed)]


def rows(df: DataFrame, *columns: str) -> list[dict]:
    return [r.asDict() for r in df.select(*columns).collect()]


def to_frame(spark: SparkSession, data: list[dict], schema: str) -> DataFrame:
    names = [part.split()[0] for part in schema.strip().split(",")]
    return spark.createDataFrame([tuple(r[n] for n in names) for r in data], schema)


def match_rules() -> list[Rule]:
    accepted = F.col("status") == "accepted"
    return [
        Rule("accepted_names_a_company", ~accepted | F.col("company_id").isNotNull()),
        Rule("accepted_is_high", ~accepted | (F.col("tier") == "high")),
        Rule("score_in_range", F.col("score").between(0, 1)),
        Rule("no_review_open", F.col("status") != "review", "warn"),
    ]


def attribution_rules() -> list[Rule]:
    return [
        Rule("share_in_range", (F.col("share_total") > 0) & (F.col("share_total") <= 1.00001)),
        Rule("share_was_reported", F.col("basis") == "reported", "warn"),
        Rule("share_not_scaled", ~F.col("was_scaled"), "warn"),
    ]


def coverage(emissions: DataFrame, attribution: DataFrame) -> DataFrame:
    """Emissions per subsector and year, and how much of them belongs to a listed company."""
    shares = attribution.groupBy("source_id").agg(F.sum("share_reported").alias("reported"), F.sum("share_total").alias("total"))
    joined = emissions.join(shares, "source_id", "left").fillna(0.0, ["reported", "total"])

    def tonnes(value):
        # The sum of floating point numbers depends on their order, and a rerun must give the same bytes
        return F.sum(value.cast("decimal(28,6)")).cast("double")

    return joined.groupBy("subsector", F.year("month_start").alias("year")).agg(
        tonnes(F.col("emissions_tco2e")).alias("emissions_tco2e"),
        tonnes(F.col("emissions_tco2e") * F.col("reported")).alias("attributed_reported_tco2e"),
        tonnes(F.col("emissions_tco2e") * F.col("total")).alias("attributed_total_tco2e"),
        F.countDistinct("source_id").alias("facilities"),
        F.countDistinct(F.when(F.col("total") > 0, F.col("source_id"))).alias("facilities_attributed"),
        F.countDistinct("month_start").alias("months"),
    ).withColumn("has_owner_data", ~F.col("subsector").isin(WITHOUT_OWNERS))
