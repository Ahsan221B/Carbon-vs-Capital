# ADR 0018: Match owners in stages and let a person decide the close calls

* **Status:** Accepted. The labels were reviewed after Phase 4, and the thresholds stay as they were
* **Date:** 2027-01-01

## Context

Climate TRACE names 2,754 owners of plants in scope. I have to find the ones that are one of my 115 companies or belong to one. A wrong match is worse than a missing one, so the target is a precision of at least 95% for what gets accepted without a person looking at it.

934 of these owners appear only inside a path. They are subsidiaries, and the source gives them no identifier at all, only a name.

## Decision

**The stages run in order of trust, and the first answer wins.**

| Stage | What it looks at | Score | Result |
|---|---|---|---|
| Analyst override | `research.analyst_overrides` | 1.00 | Accepted or ruled out |
| LEI, then PermID | The owner has the identifier of a company | 1.00 | Accepted |
| Exact name | The cleaned names are identical | 0.99 | Accepted |
| GLEIF parent | The owner is in the list of entities that a company consolidates, by LEI or by exact name | 0.98 or 0.95 | Accepted |
| Ownership chain | Climate TRACE says that a matched owner holds more than half of it | 0.93 | Accepted |
| Ownership chain, share unknown | A matched owner is the only one above it | 0.80 | Review |
| Similar name | See below | 0 to 1 | Depends on the score |

**The family comes from above.** I ask GLEIF for all children of each of my companies. That takes about a hundred calls instead of thousands, and it also gives me the names of 1,681 subsidiaries.

**Similar names are compared only when they share a distinctive word.** Words that occur in more than 1% of all names, such as power or energy, don't count. This keeps the number of comparisons small and stops two companies from meeting only because both sell energy.

**The score has two halves.** One is the spelling, as the mean of token sort, token set and Jaro-Winkler from `rapidfuzz`. The other is how many of the rare words are shared, where a rare word weighs more than a common one. Spelling alone rates Southern Power and Southern Copper as almost the same.

**Three tiers.** From 0.90 a match is accepted, from 0.75 it goes to the view `silver.owner_match_review`, and below that it is rejected. If two companies fit almost equally well, it also goes to review.

**Every owner gets a row,** also when nothing fits, with the method, the score, the version of the matcher and what the automatic stages said before an override.

**It runs on the driver.** A few thousand names don't need a cluster, and plain Python is easy to test.

## How good it is

The numbers and the list of errors are in [`eval/README.md`](../../eval/README.md). The short version:

* 102 of 107 accepted matches are right, which is 95.3%. The 95% interval runs from 89.5% to 98.0%. The target is met as a single number and not proven, because the sample is small.
* This measures the automatic matching before any override.
* All five errors come from the ownership chain. In each case the source itself is wrong or out of date, and the matcher copied it.
* Similar names add only two accepted matches. Identifiers and the family lists do the real work.

## Alternatives considered

* **A trained model:** with about 270 labels and a handful of positive pairs among similar names it would learn noise.
* **Splink or another record linkage library:** made for millions of rows on both sides.
* **Going from each owner up to its parent:** needs an LEI, which three quarters of the owners don't have.
* **Accepting similar names from 0.80:** the tune part of the labels gives two wrong matches for every five right ones there.
* **Sending the ownership chain to review as well:** it would be safer, but it means 153 decisions by hand. The sample suggests that about eleven of them are wrong, and an override for each of those is less work.

## Consequences

* GLEIF and Climate TRACE can disagree. GLEIF already lists Occidental Chemical under Berkshire, while Climate TRACE still has it under Occidental. GLEIF comes first, because it is updated every day.
* 14 of my companies have no LEI in the table and so no family list. They depend on the ownership chain.
* The universe stays at 115 companies. An owner that belongs to a listed company outside of it is rejected here.
* The word weights depend on all names in the source, so a new release can move a score a little. The version number only tells me when the code changed.

## Update: the first overrides (1 January 2027)

Seven decisions are now in `research.analyst_overrides`. Attributed emissions went from 5,802.8 Mt to 5,734.0 Mt, which is 35.4% of the scope. An eighth followed the same day: Edgewater Generation, the owner of the Fairless plant, belongs to Vistra and not to Alliant Energy. That moves emissions between two listed companies, so the total stays the same.

They taught me that two questions hide in one table. Who owns a company is one, and who gets the emissions of a plant is the other. 4C Acquisition belongs to Pinnacle West and no longer has a share of its plant. An override answers the second question, and the label in `eval/` answers the first.

An override is also all or nothing. AEP holds about 43.47% of Ohio Valley Electric, and none of it counts now. A share in the override table would solve that, and I will add one if more cases turn up.
