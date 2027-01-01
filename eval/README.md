# How good is the owner matching?

I treat the matcher like a model: a labelled sample, a target set before I looked (at least 95% precision for what is accepted without a person), thresholds chosen on one part of the sample and tested on the other, and a list of the errors.

> **The short version.** Of the owners that the matcher accepts by itself, 95.3% are right. The 95% interval runs from 89.5% to 98.0%. So the target of 95% is met as a single number, but the sample is too small to prove it.

## The sample

274 of 2,754 owners, drawn at random within seven groups, so that rare but interesting cases are well covered. The seed is fixed. `stratum_size` says how many owners each group has in total, which lets the script weight the result back to all owners.

| Group | Owners | Labelled |
|---|---|---|
| Matched by identifier or exact name | 117 | 20 |
| Matched through the GLEIF family | 92 | 30 |
| Matched through the ownership chain | 153 | 55 |
| Close calls: accepted similar names and everything in review | 74 | 74 |
| Rejected, highest scores | 80 | 45 |
| Rejected, other | 906 | 25 |
| No candidate at all | 978 | 25 |

People, states and placeholders such as "small shareholder(s)" are not in the sample. They are rejected by their type.

**What a label means.** The ticker of the company in my universe that the owner is, or that holds more than half of it, on 1 January 2027. Otherwise `none`.

**Sources.** Most come from the subsidiary lists that companies file with their 10-K, from press releases about a sale, or from GLEIF. For owners that the matcher found through GLEIF I used the path in Climate TRACE, which that stage doesn't look at. For owners found through the path, the path is no evidence, so those need another document.

**How the labels were checked.** 123 labels had a document from the start. The other 151 went through a review: two reviews of the whole list, compared row by row, and a search for a document where they were in doubt. The column `checked_by` says how each label was settled:

| `checked_by` | Labels | Meaning |
|---|---|---|
| `two reviews` | 131 | Both reviews agree with the draft. No new document was opened |
| `document` | 6 | Settled with a filing or a press release |
| `best guess` | 14 | No document was found. Most of them are owners I expect to be private |

The review changed two labels. Shady Hills Power no longer belongs to General Electric, because Seminole Electric took over the plant in December 2024. Revloc Reclamation now counts for Babcock & Wilcox, which is a best guess.

## Results

| Labels | Right | Wrong | Missed | Precision (95% interval) | Recall |
|---|---|---|---|---|---|
| **All labels (274)** | 102 | 5 | 66 | **95.3% (89.5% to 98.0%)** | 60.7% |
| With a document (129) | 60 | 5 | 26 | 92.3% (83.2% to 96.7%) | 69.8% |
| Reviewed (151) | 44 | 1 | 41 | 97.8% (88.4% to 99.6%) | 51.8% |

What to keep in mind:

* **This measures the automatic matching, before any override.** I have since corrected all five errors by hand in `research.analyst_overrides`. Counting those as right would only show that I can copy my own answers.
* The group with documents looks worse than the matcher is, because the suspicious cases were looked up first. All five errors are in it.
* I shaped the score while looking at the real names, before the sample was drawn. So the test part is not completely unseen.

| Stage | Right | Labelled |
|---|---|---|
| LEI | 20 | 20 |
| GLEIF parent | 30 | 30 |
| Ownership chain | 50 | 55 |
| Similar name | 2 | 2 |

The recall counts owners, not emissions. Most missed owners are subsidiaries whose parent is matched in the same path, so their plants are attributed anyway. Of the 66 missed ones, 57 are in the review list and wait for a decision.

## Choosing the thresholds

Only similar names have a score that can be tuned. This is the tune part of all labels. The review did not move these numbers, so the thresholds stay as they were:

| Accept from | Right | Wrong |
|---|---|---|
| 0.90 | 1 | 0 |
| 0.85 | 2 | 1 |
| 0.80 | 5 | 2 |
| 0.75 | 9 | 6 |
| 0.70 | 10 | 9 |
| 0.65 | 10 | 16 |

Below 0.90 wrong matches appear at once, so **0.90** is the line for accepting. Between 0.90 and 0.75 about half of the suggestions are right, which is worth the time of a person. Below 0.75 almost nothing new is found, so **0.75** is the line for rejecting. There are few positive cases here, so these lines are careful choices and not precise estimates.

## The errors

**Wrong matches.** All five come from the ownership chain, and in all five the source is the problem:

| Owner | Matched | Why it is wrong |
|---|---|---|
| Ohio Valley Electric Corp | AEP | AEP holds 43%, the source says 100% |
| Indiana-Kentucky Electric Corp | AEP | A subsidiary of the one above |
| Generation Bridge II Connecticut LLC | PSEG | PSEG sold these plants to ArcLight in February 2022 |
| Lively Grove Energy Partners LLC | Peabody | Peabody sold this share in 2016 |
| Shady Hills Power Co LLC | General Electric | Seminole Electric took over the plant in December 2024 |

## What I corrected by hand

Seven decisions are in `research.analyst_overrides` ([script](../sql/azure_sql/research/006_first_overrides.sql)): a `no_match` for the five errors above, and two more.

* **Talen Montana** is matched to Talen Energy. The source still has PPL above it.
* **4C Acquisition** gets a `no_match` for its plant share, and its label here stays Pinnacle West. These are two different questions. Pinnacle West [still owns the company](https://www.sec.gov/Archives/edgar/data/764622/000076462226000041/pnw-20260630.htm), but the company sold its 7% of two units of Four Corners. The label answers who owns 4C. The override answers who gets the emissions of the plant.

The effect on 2021 to 2025:

| | Before | After |
|---|---|---|
| Attributed to a listed company | 5,802.8 Mt | 5,734.0 Mt |
| Share of everything in scope | 35.8% | 35.4% |
| Share without oil and gas production and transport | 50.1% | 49.5% |

## Known limitations

* **Ohio Valley Electric.** AEP holds about 43.47% of it. The matching links an owner to a company only when the company holds more than half, and an override is all or nothing. So none of Clifty Creek and Kyger Creek counts for AEP, and its emissions are somewhat too low. Before the override they were much too high, with 100%.
* **Old owners in the source.** When a company sells a plant, the source can keep the old owner for years. I find such cases only when I look for them, so there are probably more.
* **Precision is measured before the overrides,** as said above.
* **Mergers and sales in 2026 and later need another look.** Black Hills and NorthWestern became Bright Horizon Energy (HZN) in November 2026. The source still lists the two apart, so HZN has only the plants of Black Hills here. I was not sure about this one in the review, and it should be checked with the next release. DTE Energy Resources and DTE Energy Services, Wallingford Energy and Public Service Company of New Mexico have a sale that is signed or waiting for approval.
* **One more wrong owner, found outside the sample.** The source puts Alliant Energy above Edgewater Generation, which holds the Fairless Energy Center. Edgewater belonged to [Lotus Infrastructure](https://privateequityinfo.com/directory/private-equity-portfolio-company/1/edgewater-generation), and Vistra [bought the plant](https://www.powermag.com/vistra-to-acquire-2-6-gw-gas-fleet-for-1-9b-citing-surging-u-s-power-demand) in October 2025. It was not in the sample. An eighth override corrects it ([script](../sql/azure_sql/research/007_fairless_override.sql)). Alliant goes from 17.5 to 14.1 Mt in 2025 and Vistra from 88.8 to 92.3 Mt.

**Typical misses**

* **Names with nothing in common.** H.A. Wagner LLC belongs to Talen Energy. No name matching can find that.
* **Recent deals.** NorthWestern Energy became a part of Bright Horizon Energy in November 2026, and neither source shows it yet.
* **A wrong name above it.** Talen Montana is in review with PPL as the suggestion, because the source still has PPL above it.

**Good rejections.** Eagle Specialty Materials runs coal mines and has nothing to do with Eagle Materials, which makes cement. It scores 0.85 and would have brought 20 Mt to the wrong company.

## Run it again

`python eval/evaluate.py` needs nothing but Python. To change a label, write the ticker or `none` into `checked_label` and how it was checked into `checked_by`.

`predictions.csv` is a copy of what the automatic stages said for the labelled owners, taken from `silver.owner_company_match` before the first override. To take a new copy, use the columns that start with `automatic_`.
