/*
  My eighth decision about an owner. Edgewater Generation holds one plant in my data, the
  Fairless Energy Center. The source puts Alliant Energy above it, probably because Alliant has a
  power plant that is also called Edgewater.

  Edgewater belonged to Lotus Infrastructure Partners, and Vistra bought the plant from Lotus in
  October 2025. So Vistra is the owner of today. The months before the purchase go back to
  Lotus through the deal lotus_2025 in databricks/seed/ownership_deals.csv.

  The script can run again. It leaves an owner alone that already has a decision.
  Run this in sqldb-research. The change reaches silver and gold through CDC.
*/

INSERT INTO research.analyst_overrides (owner_entity_id, owner_name, decision, company_id, reason, reviewed_by)
SELECT N'N5FC7A4A36DCB4B4', N'Edgewater Generation LLC', 'match', c.company_id,
    N'Vistra bought the Fairless plant from Lotus in October 2025. The source puts Alliant Energy above it, which never owned it.',
    N'Approved by Ahsan Mustafa'
FROM research.company_universe AS c
WHERE c.ticker = 'VST'
    AND NOT EXISTS (SELECT 1 FROM research.analyst_overrides AS o WHERE o.owner_entity_id = N'N5FC7A4A36DCB4B4');
GO
