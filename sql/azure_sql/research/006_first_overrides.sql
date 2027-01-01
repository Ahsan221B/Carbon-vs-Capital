/*
  My first seven decisions about owners, from the error list of the evaluation in Phase 4.

  They correct which company gets the emissions of a plant. They don't say who owns a company.
  4C Acquisition shows the difference: Pinnacle West still owns it, and the label in eval/ says so,
  but 4C sold its share of Four Corners, so that share must not count for Pinnacle West.

  An override is all or nothing. AEP holds about 43.47% of Ohio Valley Electric, and a no_match
  leaves out that part as well. This is a known limitation, see eval/README.md.

  The script can run again. It leaves an owner alone that already has a decision.
  Run this in sqldb-research. The change reaches silver and gold through CDC.
*/

INSERT INTO research.analyst_overrides (owner_entity_id, owner_name, decision, company_id, reason, reviewed_by)
SELECT d.owner_entity_id, d.owner_name, d.decision, c.company_id, d.reason, N'Approved by Ahsan Mustafa'
FROM (VALUES
    ('N3DE18B82211E293', N'Ohio Valley Electric Corp', 'no_match', NULL,
        N'AEP holds about 43.47% and shares control with other utilities, so it has no majority. The source says 100%.'),
    ('N59966B073ECA9F9', N'Indiana-Kentucky Electric Corp', 'no_match', NULL,
        N'A subsidiary of Ohio Valley Electric Corp, where AEP has no majority.'),
    ('N6C851AE9C877E6D', N'Generation Bridge II Connecticut LLC', 'no_match', NULL,
        N'PSEG sold its fossil plants in Connecticut to ArcLight in February 2022. The source is out of date.'),
    ('NF9F8EF601CBC415', N'Lively Grove Energy Partners LLC', 'no_match', NULL,
        N'Peabody sold its share of Prairie State in 2016. The source is out of date.'),
    ('N79F40963E3B39AF', N'Talen Montana LLC', 'match', 'TLN',
        N'A subsidiary of Talen Energy, which PPL gave up in 2015. The source still puts PPL above it.'),
    ('N26C54162C6286DB', N'Shady Hills Power Co LLC', 'no_match', NULL,
        N'Seminole Electric took over the plant in December 2024. The source still puts General Electric above it.'),
    ('N0709599452FFE7D', N'4C Acquisition LLC', 'no_match', NULL,
        N'For the plant share only. Pinnacle West still owns 4C, but 4C sold its 7% of Four Corners units 4 and 5 to NTEC in July 2018 (Pinnacle West 10-Q for June 2026).')
) AS d (owner_entity_id, owner_name, decision, ticker, reason)
LEFT JOIN research.company_universe AS c ON c.ticker = d.ticker
WHERE NOT EXISTS (SELECT 1 FROM research.analyst_overrides AS o WHERE o.owner_entity_id = d.owner_entity_id);
GO
