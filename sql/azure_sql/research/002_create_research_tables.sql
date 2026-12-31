/*
  These tables play the part of an internal system that analysts maintain. They hold the
  current state only. History is built later in silver from change data capture, so every
  table has a primary key, which CDC needs for net changes.

  prior_cik is for companies that reorganised under a new SEC registration, like ExxonMobil in
  2026. Their older filings stay under the previous number.
  This runs in sqldb-research.
*/

CREATE SCHEMA research;
GO

CREATE TABLE research.company_universe
(
    company_id        INT IDENTITY(1,1) NOT NULL,
    cik               CHAR(10)          NOT NULL,
    prior_cik         CHAR(10)          NULL,
    ticker            VARCHAR(12)       NOT NULL,
    company_name      NVARCHAR(200)     NOT NULL,
    lei               CHAR(20)          NULL,
    permid            VARCHAR(20)       NULL,
    isin              CHAR(12)          NULL,
    sic               CHAR(4)           NULL,
    sector            VARCHAR(40)       NOT NULL,
    legal_country     CHAR(2)           NULL,
    ct_entity_id      VARCHAR(20)       NOT NULL,
    match_method      VARCHAR(40)       NOT NULL,
    inclusion_reason  NVARCHAR(400)     NULL,
    is_active         BIT               NOT NULL CONSTRAINT df_company_universe_is_active DEFAULT (1),
    created_at        DATETIME2(3)      NOT NULL CONSTRAINT df_company_universe_created_at DEFAULT (SYSUTCDATETIME()),
    updated_at        DATETIME2(3)      NOT NULL CONSTRAINT df_company_universe_updated_at DEFAULT (SYSUTCDATETIME()),
    updated_by        NVARCHAR(128)     NOT NULL CONSTRAINT df_company_universe_updated_by DEFAULT (SUSER_SNAME()),

    CONSTRAINT pk_company_universe PRIMARY KEY (company_id),
    CONSTRAINT uq_company_universe_cik UNIQUE (cik),
    CONSTRAINT ck_company_universe_cik CHECK (cik NOT LIKE '%[^0-9]%'),
    CONSTRAINT ck_company_universe_lei CHECK (lei IS NULL OR LEN(lei) = 20)
);
GO

/* Some companies have no LEI in the source, so only the known ones have to be unique. */
CREATE UNIQUE INDEX uq_company_universe_lei ON research.company_universe (lei) WHERE lei IS NOT NULL;
GO

CREATE TABLE research.portfolio_holdings
(
    portfolio_code    VARCHAR(30)       NOT NULL,
    company_id        INT               NOT NULL,
    as_of_date        DATE              NOT NULL,
    weight_pct        DECIMAL(9,6)      NOT NULL,
    created_at        DATETIME2(3)      NOT NULL CONSTRAINT df_portfolio_holdings_created_at DEFAULT (SYSUTCDATETIME()),
    updated_at        DATETIME2(3)      NOT NULL CONSTRAINT df_portfolio_holdings_updated_at DEFAULT (SYSUTCDATETIME()),

    CONSTRAINT pk_portfolio_holdings PRIMARY KEY (portfolio_code, company_id, as_of_date),
    CONSTRAINT fk_portfolio_holdings_company FOREIGN KEY (company_id) REFERENCES research.company_universe (company_id),
    CONSTRAINT ck_portfolio_holdings_weight CHECK (weight_pct > 0 AND weight_pct <= 100)
);
GO
