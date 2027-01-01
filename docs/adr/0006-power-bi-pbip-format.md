# ADR 0006: Store the Power BI report as text, not as .pbix

- **Status:** Accepted (changes the brief's deliverable from ".pbix plus screenshots")
- **Date:** 2026-09-28

## Context

The brief asks for the Power BI report to be committed to the public repo. A `.pbix` file is a single binary. In import mode it also contains a copy of the model's data, which makes it large, impossible to review in a pull request, and a way for data to leak into Git.

## Decision

Save the report as a **Power BI Project (`.pbip`)**. The report definition and semantic model are stored as text files (JSON and TMDL) that Git can diff. The following local-only files are git-ignored:

- `.pbi/localSettings.json`
- `.pbi/cache.abf`, which holds the cached data

Screenshots of each report page go in `powerbi/screenshots/`.

## Alternatives considered

- **Commit the `.pbix`:** the simplest option, but the file is binary, can't be reviewed, and contains data.
- **Screenshots only:** hides the DAX and the model design, which are part of what reviewers want to see.

## Consequences

- DAX measures and model changes can be reviewed like code in pull requests.
- Anyone cloning the repo must refresh the report against their own Snowflake account to see data.
- If a single-file download is needed, a `.pbix` can still be exported for a GitHub Release, kept out of Git history.

## Update, 2027-01-02

The goal stays the same: everything that matters is text in Git, and no data gets in. The format changed, because Power BI Desktop runs only on Windows and I work on a Mac. I built the report in the browser with a free license.

* **The model is TMDL text** in `powerbi/model/`. The TMDL view of the service accepts it as a script.
* **The pages come from a script**, `powerbi/build_report.py`. It writes a `.pbix` file of about 17 KB that holds only the layout and a link to the semantic model. I import that file and don't commit it.
* **A test reads the script** and stops a page from using a field that doesn't exist, or from losing the disclaimer.

What I give up: the layout format inside a `.pbix` file is not documented by Microsoft, so a later version of the service could reject it. Then I would have to place the 34 elements by hand, and the model, the measures and the numbers would stay. A change that somebody makes in the browser also doesn't come back into the script by itself.

I looked at two other ways. A virtual Windows machine costs money and only solves the saving of the file. Git integration of the service needs a paid workspace.
