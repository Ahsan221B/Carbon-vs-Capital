# How good is the owner matching?

I treat the matcher like a model: a labelled sample, a target set before I looked (at least 95% precision for what is accepted without a person), thresholds chosen on one part of the sample and tested on the other, and a list of the errors.

> **These results are provisional.** The labels are drafts. 123 of them rest on a document that the matcher did not use, and 151 still have to be looked up. The final result is the one in the group "checked", and that group is empty until I have gone through the list.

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

## Results on the draft labels

| Labels | Right | Wrong | Missed | Precision (95% interval) | Recall |
|---|---|---|---|---|---|
| Checked by me | 0 | 0 | 0 | not yet | not yet |
| Draft with a document (123) | 58 | 4 | 25 | 93.5% (84.6% to 97.5%) | 69.9% |
| All drafts (274) | 103 | 4 | 65 | 96.3% (90.8% to 98.5%) | 61.3% |

Three warnings about these numbers:

* The group with documents looks worse than the matcher is, because I looked up the suspicious cases first. All four errors are in it.
* The target of 95% lies inside both intervals. So I can't claim yet that it is reached.
* I shaped the score while looking at the real names, before the sample was drawn. So the test part is not completely unseen.

| Stage | Right | Labelled |
|---|---|---|
| LEI | 20 | 20 |
| GLEIF parent | 30 | 30 |
| Ownership chain | 51 | 55 |
| Similar name | 2 | 2 |

The recall counts owners, not emissions. Most missed owners are subsidiaries whose parent is matched in the same path, so their plants are attributed anyway. Of the 65 missed ones, 56 are in the review list and wait for a decision.

## Choosing the thresholds

Only similar names have a score that can be tuned. This is the tune part of all drafts:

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

**Wrong matches.** All four come from the ownership chain, and in all four the source is the problem:

| Owner | Matched | Why it is wrong |
|---|---|---|
| Ohio Valley Electric Corp | AEP | AEP holds 43%, the source says 100% |
| Indiana-Kentucky Electric Corp | AEP | A subsidiary of the one above |
| Generation Bridge II Connecticut LLC | PSEG | PSEG sold these plants to ArcLight in February 2022 |
| Lively Grove Energy Partners LLC | Peabody | Peabody sold this share in 2016 |

They touch five plants. Ruling them out takes 65.9 Mt away from listed companies, which is 1.1% of everything attributed. The decisions belong in `research.analyst_overrides`.

**Typical misses**

* **Names with nothing in common.** H.A. Wagner LLC belongs to Talen Energy. No name matching can find that.
* **Recent deals.** NorthWestern Energy became a part of Bright Horizon Energy in November 2026, and neither source shows it yet.
* **A wrong name above it.** Talen Montana is in review with PPL as the suggestion, because the source still has PPL above it.

**Good rejections.** Eagle Specialty Materials runs coal mines and has nothing to do with Eagle Materials, which makes cement. It scores 0.85 and would have brought 20 Mt to the wrong company.

## Check the labels and get the final result

1. Open `owner_labels.csv`. The rows that need a look come first, and `check_order` 1 are the accepted matches, which decide the precision. There are 45 of them.
2. Write the right ticker, or `none`, into `checked_label`, and a name into `checked_by`.
3. Run `python eval/evaluate.py`. It needs nothing but Python.

`predictions.csv` is a copy of the rows of `silver.owner_company_match` for the labelled owners.
