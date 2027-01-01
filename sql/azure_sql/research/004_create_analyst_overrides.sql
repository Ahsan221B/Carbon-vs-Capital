/*
  Analysts will correct wrong links between a Climate TRACE owner and a listed company here.
  One row is one decision about one owner. A match names the company, a no_match says that the
  owner is not a listed company. These decisions always win over the automatic matching.

  I create the table now so that its changes are captured from the first row. It stays empty
  until the matching in Phase 4 gives the analysts something to review.
  Run this in sqldb-research.
*/

CREATE TABLE research.analyst_overrides
(
    override_id      INT IDENTITY(1,1) NOT NULL,
    owner_entity_id  VARCHAR(20)       NOT NULL,
    owner_name       NVARCHAR(300)     NOT NULL,
    decision         VARCHAR(10)       NOT NULL,
    company_id       INT               NULL,
    reason           NVARCHAR(400)     NULL,
    reviewed_by      NVARCHAR(128)     NOT NULL CONSTRAINT df_analyst_overrides_reviewed_by DEFAULT (SUSER_SNAME()),
    created_at       DATETIME2(3)      NOT NULL CONSTRAINT df_analyst_overrides_created_at DEFAULT (SYSUTCDATETIME()),
    updated_at       DATETIME2(3)      NOT NULL CONSTRAINT df_analyst_overrides_updated_at DEFAULT (SYSUTCDATETIME()),

    CONSTRAINT pk_analyst_overrides PRIMARY KEY (override_id),
    CONSTRAINT uq_analyst_overrides_owner UNIQUE (owner_entity_id),
    CONSTRAINT fk_analyst_overrides_company FOREIGN KEY (company_id) REFERENCES research.company_universe (company_id),
    CONSTRAINT ck_analyst_overrides_decision CHECK (decision IN ('match', 'no_match')),
    CONSTRAINT ck_analyst_overrides_match_has_company
        CHECK ((decision = 'match' AND company_id IS NOT NULL) OR (decision = 'no_match' AND company_id IS NULL))
);
GO
