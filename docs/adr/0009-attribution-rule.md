# ADR 0009: The listed company closest to the plant gets the emissions

* **Status:** Accepted
* **Date:** 2027-01-01

## Context

The ownership file lists every owner of a plant at every level: the company that runs it, the parent of that company, and the funds that hold shares of the parent. Adding up those rows makes Vanguard one of the biggest emitters in the country (notebook 02). I need one rule that says which company gets which share of a plant.

Three things make this harder than it sounds:

* One listed company can own part of another. Berkshire Hathaway holds 6.7% of Chevron and 34% of Occidental.
* The share is unknown for 5,434 of the 13,853 paths (39%). For refining, chemicals, copper, iron ore and aluminum it is never known.
* Sometimes the source is out of date. It still puts PPL above Talen Montana, a company that PPL gave up in 2015.

## Decision

**1. Start at the plant and walk up. The first listed company I meet gets the share.** Everyone above it is an investor. So the Chevron refineries belong to Chevron, and PacifiCorp, which has no shares of its own, leads to Berkshire.

**2. Each route from that company down to the plant counts once.** Six rows with six different funds above Con Edison hold the same route from Con Edison to the plant, and I count it one time. Two different routes, for example through two subsidiaries, add up.

**3. If the same company appears more than once in a route, its highest position counts.** A parent that holds 60% of a subsidiary gets 60% of its plant, also when I matched the subsidiary to the parent.

**4. Unknown shares are filled in and flagged.** What the known owners of something leave over is split equally between its unknown owners. A single unknown owner therefore counts as owning all of it. The result is stored in two columns that never mix: `share_reported` and `share_assumed`.

**5. No plant gives away more than 100%.** If the source claims more, I scale the shares down and set `was_scaled`. In release v5.10.0 this never happens.

**6. An analyst can cut a chain.** A `no_match` on an owner means that nobody above it gets the plant either.

**7. Emissions follow the owner of today.** The source has one owner per plant and no dates, so a plant that was sold in 2024 counts for its new owner in 2021 as well.

## What it gives

Emissions from 2021 to 2025, release v5.10.0. The seven overrides of ADR 0018 came later and bring the last column to 5,734.0 Mt, 35.4% and 49.5%. An eighth doesn't change these totals:

| | Reported shares only | With assumed shares |
|---|---|---|
| Attributed to a listed company | 4,281.8 Mt | 5,802.8 Mt |
| Share of everything in scope (16,199.4 Mt) | 26.4% | 35.8% |
| Share without oil and gas production and transport (11,581.6 Mt) | 37.0% | 50.1% |

Without the matching of subsidiaries in ADR 0018, using only owners that are themselves a company of my universe, the last column would be 34.9% and 48.8%.

The 38.9% I reported before counted the whole plant as soon as a company owned any part of it. The new numbers count only its share.

## Alternatives considered

* **Only reported shares:** nothing assumed, but refining would disappear completely, and with it Marathon, Valero and Exxon.
* **Assume 100% for every unknown share:** simple, and what the brief suggests. It breaks when two unknown owners stand next to each other, because the plant would count twice.
* **Give investors their part:** right for a question about portfolios, which gold answers with the holdings table. Doing it here as well would count the same ton twice.
* **Operational control instead of equity:** the other common way to report emissions. The source knows operators for very few plants.

## Consequences

* Every result has to say whether it includes the assumed shares. A quarter of the attributed emissions rests on them.
* Constellation shows the effect best. It has 29 Mt with reported shares and 254 Mt with assumed ones, because the source doesn't say how much of Calpine it owns. It bought all of it in January 2026.
* Rule 7 is the biggest weakness for a study of stock returns. Emissions of 2022 from a plant that changed hands later belong to a different company than the one investors looked at in 2022. [ADR 0020](0020-owners-in-the-past.md) handles the largest deals in gold.
