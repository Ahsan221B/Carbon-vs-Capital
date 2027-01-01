# Setup log

Manual record of every cloud resource, in creation order. Resources are created by hand
until Phase 7, when this log becomes the specification for Terraform (see ADR 0003).

**Conventions**
- Region: East US 2 (ADR 0001)
- All resources live in `rg-carbon-capital-dev`, so deleting the resource group tears down the whole environment
- Tags on every resource: `project=carbon-vs-capital`, `env=dev`, `owner=zef`
- Naming: Microsoft Cloud Adoption Framework prefixes (`rg-`, `st`, `kv-`, `dbw-`, `adf-`, `sql-`)

---

## 2026-09-28 — Cost budget

| Setting | Value |
|---|---|
| Name | `cvc-monthly-budget` |
| Scope | Billing account |
| Amount | 20 USD / month (resets monthly) |
| Validity | 2026-09-01 to 2027-09-30 |
| Alerts | Actual 50% ($10), actual 80% ($16), actual 100% ($20), forecasted 100% ($20) |
| Recipient | Owner's email |

> The subscription is pay-as-you-go with **no spending limit**. The budget only sends alerts;
> it never stops resources. Cost control relies on auto-termination, auto-pause and auto-suspend
> settings on each resource.

---

## 2026-09-28 — Resource group

| Setting | Value |
|---|---|
| Name | `rg-carbon-capital-dev` |
| Region | East US 2 |

---

## 2026-09-28 — Storage account (ADLS Gen2)

| Setting | Value | Why |
|---|---|---|
| Name | `stcarboncapdevzm` | Globally unique; `st` prefix |
| Kind | StorageV2 (general purpose v2) | |
| Primary service | Azure Blob Storage or Azure Data Lake Storage | |
| Performance | Standard | Premium SSD gives batch workloads no benefit |
| Redundancy | LRS | Dev environment; landing data can be re-downloaded (see known limitations) |
| Hierarchical namespace | **Enabled** | Makes the account ADLS Gen2: real directories and atomic renames for Spark/Delta |
| Access tier | Hot | Data is read frequently; Cool charges per read and has a 30-day minimum |
| Secure transfer | Enabled | |
| Minimum TLS | 1.2 | |
| Blob anonymous access | Disabled | |
| Storage account key access | Enabled | To be disabled in Phase 7 hardening |
| Default to Entra authorization in portal | Enabled | The portal uses identity-based access, like the rest of the project |
| Cross-tenant replication | Disabled | |
| SFTP / NFS v3 | Disabled | |
| Public network access | Enabled from all networks | Private endpoints not used (cost) |
| Routing | Microsoft network routing | |
| Blob soft delete | Enabled, 7 days | |
| Container soft delete | Enabled, 7 days | |
| Versioning / change feed | Disabled | Delta keeps its own version history |
| Point-in-time restore | Disabled | |
| Encryption | Microsoft-managed keys | |
| Defender for Storage | Disabled | Cost (~$10/month per account) |

**Containers** (all with private access)

| Container | Purpose |
|---|---|
| `landing` | Source files exactly as received (zips, raw JSON), before conversion |
| `bronze` | Raw data as append-only Delta tables, with ingestion metadata |
| `silver` | Cleaned, conformed and matched Delta tables |
| `gold` | Star schema and metric tables |

**Access control (RBAC)**

| Principal | Role | Scope |
|---|---|---|
| Zef (user) | Storage Blob Data Contributor | Storage account |

> Being subscription Owner grants control-plane rights (manage the account) but **not**
> data-plane rights (read or write blobs using Entra authentication). The data role above is required.

**Estimated cost:** under $1/month at project scale (storage about $0.02/GB-month plus transactions).

---

## 2026-09-28 — Key Vault

| Setting | Value | Why |
|---|---|---|
| Name | `kv-carboncap-dev-zm` | Globally unique; `kv-` prefix |
| Region | East US 2 | |
| Pricing tier | Standard | Premium only adds HSM-backed keys; not needed |
| Permission model | Azure RBAC | Current recommendation; same role system as storage (not legacy access policies) |
| Soft-delete retention | 7 days (minimum) | Soft delete is mandatory; a deleted vault's name stays reserved during retention |
| Purge protection | Disabled | Would block permanent deletion until retention ends and can't be turned off again; enable in production |
| Resource access (VMs, ARM templates, disk encryption) | All disabled | Not used |
| Public network access | Enabled from all networks | Private endpoints not used (cost) |
| Tags | `project=carbon-vs-capital`, `env=dev`, `owner=zef` | |

**Access control (RBAC)**

| Principal | Role | Scope |
|---|---|---|
| Zef (user) | Key Vault Secrets Officer | Key Vault |

> As with storage: subscription Owner can manage the vault (control plane)
> but can't read or write secrets (data plane) without a data role.

**Secrets**

| Name | Purpose |
|---|---|
| `smoke-test` | Dummy value used to test Databricks → secret scope → Key Vault access. Delete after Phase 0 |

**Planned secrets:** Snowflake loader private key and passphrase (Phase 6), Stooq API key and
OpenFIGI API key (Phase 1). Azure SQL will use Entra-only authentication, so no SQL password is stored.

**Estimated cost:** effectively $0 (Standard tier: about $0.03 per 10,000 operations, no base fee).

---

## 2026-09-28 — Compute quota (East US 2)

Classic Databricks clusters run as virtual machines in this subscription, so they need
per-VM-family vCPU quota. New pay-as-you-go subscriptions start with 0 for most families.

**Resource providers registered** (free; required before quotas are visible or usable)

| Provider | Needed for |
|---|---|
| `Microsoft.Compute` | Virtual machines behind Databricks clusters; compute quotas |
| `Microsoft.Databricks` | Databricks workspace and access connector |
| `Microsoft.Network` | Virtual network created for the workspace |
| `Microsoft.Quota` | Quota increase requests from the portal |

**Quota requests**

| Family | Requested | Result |
|---|---|---|
| Standard DADSv5 | 8 vCPUs | Refused (self-service): "high in demand in East US 2" |
| Standard DDSv5 | 8 vCPUs | Refused (self-service), then **approved via support request `2609280030003568`** |
| Standard DSv5 | 8 vCPUs | Refused (self-service) |

**Current limits**

| Quota | Limit |
|---|---|
| Total Regional vCPUs | 10 |
| Standard DDSv5 Family vCPUs | **8** |
| Total Regional Low-priority (Spot) vCPUs | 3 (too low for a 4-vCPU node) |

**Cluster node type:** `Standard_D4ds_v5` (4 vCPUs, 16 GB RAM, local SSD).
The 8-vCPU quota allows at most two single-node clusters at once (one interactive, one job).
Compute strategy: ADR 0008 (supersedes ADR 0007). See "First compute" below: the SKU itself is
currently restricted for this subscription, which is a separate gate from quota.

> Notes
> - DSv3 is flagged End of Life by the portal; avoid it even though older tutorials use it.
> - v6 families have quota but aren't in Databricks' supported node type list.
> - Check quotas: `az vm list-usage --location eastus2 -o table | grep -i "DDSv5"`
> - Check SKU access: `az vm list-skus --location eastus2 --size Standard_D4ds_v5 --all -o table`

---

## 2026-09-29 — Azure Databricks workspace

| Setting | Value | Why |
|---|---|---|
| Name | `dbw-carboncap-dev` | `dbw-` prefix |
| Region | East US 2 | ADR 0001 |
| Pricing tier | Trial (Premium, 14 days of free DBUs) | Premium is required for Unity Catalog |
| **Trial ends** | **2026-10-13** | After this, DBUs are billed at the Premium rate |
| Workspace type | Hybrid (classic + serverless) | ADR 0008: classic by default; serverless used while classic SKUs are restricted |
| Managed resource group | `rg-carbon-capital-dev-dbw-managed` | Named explicitly instead of the auto-generated name |
| Secure cluster connectivity (No Public IP) | **Disabled** | Avoids an auto-created NAT gateway (~$30+/month, always on) |
| VNet injection | No | Databricks-managed network |
| Tags | `project=carbon-vs-capital`, `env=dev`, `owner=zef` | Inherited by clusters as default tags |

**Managed resource group contents** (locked by Databricks with a deny assignment; don't modify)

| Resource | Purpose |
|---|---|
| `workers-vnet`, `workers-sg` | Network and security rules for cluster VMs |
| `dbstorage…` | The workspace's internal storage |
| `dbmanagedidentity` | Identity Databricks uses internally |
| `unity-catalog-access-connector` | Auto-created access connector; **not used**, because we create our own (see below) |

**Unity Catalog:** enabled automatically; a regional metastore is attached.

| Catalog | Notes |
|---|---|
| `dbw_carboncap_dev` | Auto-created default workspace catalog, stored in managed storage; not used for project data |
| `system` | Databricks system tables (billing, audit, lineage) |
| `samples` | Read-only demo data shared by Databricks |

**Serverless Starter Warehouse** (auto-created)

| Setting | Value |
|---|---|
| Type / size | Serverless SQL, 2X-Small |
| Auto stop | 5 minutes |
| Scaling | Max 1 cluster |
| Note | Bills only while running; previewing data in Catalog Explorer can start it. Not needed, because Snowflake serves BI |

**Cluster policy: `carboncap-interactive-single-node`** (interactive clusters only; job-cluster policy in Phase 1)

| Rule | Value |
|---|---|
| Cluster type | All-purpose only |
| Topology | Single node (0 workers) |
| Node type | `Standard_D4ds_v5` (fixed) |
| Auto-termination | 15 minutes (fixed) |
| Photon | Off (`runtime_engine = STANDARD`) |
| Availability | On-demand (no Spot) |
| Runtime | Latest LTS by default |
| Access mode | Dedicated (`SINGLE_USER`), Unity Catalog-enabled |
| Tags | Not set in the policy; `project`, `env`, `owner` are inherited from the workspace's Azure tags (setting them in the policy caused a naming conflict) |

> A workspace admin can still create clusters outside the policy; it's a guardrail against mistakes.
> The 8-vCPU DDSv5 quota is the hard limit (at most two single-node clusters).

**Estimated cost:** workspace $0; managed storage cents per month; clusters billed only while running
(during the trial, mainly the VM, roughly $0.20–0.25/hour for D4ds_v5).

---

## 2026-09-29 — Access connector (Unity Catalog → ADLS)

| Setting | Value | Why |
|---|---|---|
| Name | `ac-carboncap-dev` | Our own connector, not the auto-created one in the locked managed resource group |
| Resource group | `rg-carbon-capital-dev` | Storage access survives a workspace rebuild; reusable by future workspaces |
| Region | East US 2 | |
| Identity | System-assigned managed identity | No keys or secrets; Azure issues and rotates tokens |
| Tags | `project=carbon-vs-capital`, `env=dev`, `owner=zef` | |

**Access control (RBAC) on `stcarboncapdevzm`**

| Principal | Role | Scope |
|---|---|---|
| Zef (user) | Storage Blob Data Contributor | Storage account |
| `ac-carboncap-dev` (managed identity) | Storage Blob Data Contributor | Storage account |

> Azure grants coarse account-level access to the connector; Unity Catalog enforces fine-grained,
> per-user access to catalogs, schemas, tables and external locations.

**Not used:** `unity-catalog-access-connector` in the managed resource group (auto-created with the workspace).

**Estimated cost:** $0.

---

## 2026-09-29 — Unity Catalog storage credential and external locations

**Storage credential**

| Name | Type | Identity | Purpose |
|---|---|---|---|
| `cred_carboncap_adls` | Azure Managed Identity | Access connector `ac-carboncap-dev` (system-assigned) | Unity Catalog's identity for reaching `stcarboncapdevzm` |

**External locations**

| Name | URL | Credential |
|---|---|---|
| `ext_landing` | `abfss://landing@stcarboncapdevzm.dfs.core.windows.net/` | `cred_carboncap_adls` |
| `ext_bronze` | `abfss://bronze@stcarboncapdevzm.dfs.core.windows.net/` | `cred_carboncap_adls` |
| `ext_silver` | `abfss://silver@stcarboncapdevzm.dfs.core.windows.net/` | `cred_carboncap_adls` |
| `ext_gold` | `abfss://gold@stcarboncapdevzm.dfs.core.windows.net/` | `cred_carboncap_adls` |

Test connection: read, list, write, delete, path exists and hierarchical namespace all passed.

**File events: not configured.** The test failed with 403 because the connector lacks Storage Account
Contributor, EventGrid EventSubscription Contributor and Storage Queue Data Contributor. Not granted
on purpose: Storage Account Contributor is a broad control-plane role (it can read account keys).
Auto Loader will use directory listing, which is fine at this file volume. Revisit in Phase 2.

> Pattern: Azure RBAC gives the connector coarse access to the storage account; Unity Catalog
> grants control per-user access per path. No mount points, storage keys or service principal secrets.

**Not used:** credential and external location `dbw_carboncap_dev` (auto-created for the default workspace catalog).

**Estimated cost:** $0 (metadata only).

---

## 2026-09-29 — Unity Catalog catalog, schemas and volume

| Object | Type | Storage |
|---|---|---|
| `carbon_capital` | Catalog (Standard) | `abfss://gold@stcarboncapdevzm.dfs.core.windows.net/_catalog_default` (fallback only) |
| `carbon_capital.bronze` | Schema (managed tables) | `abfss://bronze@stcarboncapdevzm.dfs.core.windows.net/managed` |
| `carbon_capital.silver` | Schema (managed tables) | `abfss://silver@stcarboncapdevzm.dfs.core.windows.net/managed` |
| `carbon_capital.gold` | Schema (managed tables) | `abfss://gold@stcarboncapdevzm.dfs.core.windows.net/managed` |
| `carbon_capital.landing` | Schema (volumes only) | none of its own |
| `carbon_capital.landing.raw` | External volume | `abfss://landing@stcarboncapdevzm.dfs.core.windows.net/files` |

- Tables are Unity Catalog **managed** tables stored in our own containers (not Databricks' internal storage).
- Code reads source files as `/Volumes/carbon_capital/landing/raw/...`; the physical path is never hard-coded.
- Managed locations and the volume use separate sibling sub-paths, because Unity Catalog forbids overlapping managed storage with external volumes.
- The auto-created `default` schema was deleted, so tables created without a schema fail instead of landing in the fallback location.
- Verified by uploading a test CSV through Catalog Explorer and finding it in the `landing` container.

**Estimated cost:** $0 (metadata only).

---

## 2026-09-29 — Key Vault-backed secret scope

| Setting | Value |
|---|---|
| Scope name | `kv-carboncap` |
| Backend | Azure Key Vault `kv-carboncap-dev-zm` (`https://kv-carboncap-dev-zm.vault.azure.net/`) |
| Manage principal | Creator |

**Access control (RBAC) on `kv-carboncap-dev-zm`**

| Principal | Role | Why |
|---|---|---|
| Zef (user) | Key Vault Secrets Officer | Create and manage secrets |
| AzureDatabricks (enterprise app `2ff814a6-3304-4ab8-85cb-cd0e6f879c1d`) | Key Vault Secrets User | Lets the secret scope read secrets (read-only) |

- Secrets stay in Key Vault (rotation and audit in Azure); code uses `dbutils.secrets.get("kv-carboncap", "<name>")`.
- Notebook output redacts secret values, but redaction is a convenience, not a security control:
  anyone who can run code with access to the scope can recover the value. The real protection is who can
  use the scope and the vault (scope permissions and Azure RBAC).
- The application (client) ID above is the same in every tenant; the service principal's object ID in our tenant is different. That's expected.

**Estimated cost:** $0.

---

## 2026-09-29 — First compute and end-to-end smoke test

**Classic cluster (blocked)**

| Setting | Value |
|---|---|
| Cluster | `carboncap-dev-interactive` (all-purpose, policy `carboncap-interactive-single-node`) |
| Result | Failed to start: `CLOUD_PROVIDER_RESOURCE_STOCKOUT` |
| Diagnosis | `az vm list-skus --location eastus2 --all`: D4ds_v5, D4ads_v5, D4s_v5, E4bds_v5 = `NotAvailableForSubscription` |
| Action | Support request to lift the SKU restriction (quota already approved in request 2609280030003568) |

> Three separate gates for Azure VMs: quota (vCPU permission), SKU access (per subscription and region), capacity.

**Smoke test on serverless compute** (scratch notebook, not committed)

| Check | Result |
|---|---|
| `dbutils.secrets.get("kv-carboncap", "smoke-test")` | Value read, redacted in output (length 19) |
| Write + read CSV via `/Volumes/carbon_capital/landing/raw/` | 2 rows read back; file visible in `landing/files/` |
| Managed Delta table in `carbon_capital.bronze` | Stored under `abfss://bronze@stcarboncapdevzm.dfs.core.windows.net/managed/__unitystorage/...` |
| Clean-up | Test table dropped, test files removed (verified in the Storage browser) |

Phase 0 done criterion met: a Databricks notebook reads a file from ADLS through Unity Catalog.

**Cost:** serverless, billed per second only while running (a few cents at most); verify in Cost Management.

---

## 2026-11-06: Azure SQL region access request

I tried to create the Azure SQL logical server for the free offer database in East US 2, and the portal blocked it with this message: "Your subscription does not have access to create a server in the selected region."

This is a separate gate from vCPU quota and from VM SKU restrictions. New pay as you go subscriptions often need region access approved before they can create SQL servers in busy regions.

| Field | Value |
|---|---|
| Support request ID | 2611050050004788 |
| Type | Service and subscription limits (quotas) |
| Problem type | SQL Database |
| Request | Region access, East US 2, 2 vCores |
| Severity | C (minimal impact) |
| Support plan | Basic (free) |
| Status | Approved on 2026-11-10 (quota `DBRegionEnablementWhitelist` set to 2) |

Microsoft first asked which SKU I needed. I replied with General Purpose, serverless, Standard-series (Gen5), 2 vCores, free offer, and they approved region access the next day.

I waited for East US 2 instead of switching regions. The free offer keeps every free database in a subscription in the region of the first one, and the rest of the project lives in East US 2 (ADR 0001).

> How to reach the quota flow: open Help + support, select Create a support request, search for `quota`, choose **None of the above** for the service, then pick Service and subscription limits (quotas). Choosing SQL Database as the service leads to technical support instead, which needs a paid plan.

**Estimated cost:** $0. Quota requests are free on the Basic plan.

---

## 2026-11-12: Azure SQL logical server and databases

The research database plays the part of an internal system that analysts maintain: the company universe, sample portfolio holdings and, later, analyst overrides of entity matches. Their edits are what change data capture will pick up in Phase 3.

**Logical server**

| Setting | Value | Why |
|---|---|---|
| Name | `sql-carboncap-dev-zm` | Globally unique; `sql-` prefix |
| FQDN | `sql-carboncap-dev-zm.database.windows.net` | |
| Resource group | `rg-carbon-capital-dev` | |
| Region | East US 2 | Same region as everything else (ADR 0001) |
| Authentication | Microsoft Entra only | No SQL passwords to store or rotate; ADF will connect with its managed identity |
| Entra admin | My own account (shown as a guest in my tenant) | Personal project; a group would be better in a team |
| Public network access | Selected networks | Only the firewall rules below can connect |
| Firewall rule | My home IP address (`ClientIp-2026-11-12`) | Lets me use the portal Query editor and local tools; my IP can change, so I may need to update it |
| Allow Azure services | On | ADF's shared integration runtime has no fixed IP, and SQL firewall rules can't use service tags |
| Minimum TLS | 1.2 | |
| Connection policy | Default | Redirect inside Azure, proxy from outside |

**Database**

| Setting | Value | Why |
|---|---|---|
| Name | `sqldb-research` | |
| Offer | Azure SQL Database free offer | 100,000 vCore seconds, 32 GB data and 32 GB backup free every month, for the life of the subscription |
| Tier | General Purpose, serverless, Gen5, 2 vCores | Set by the free offer; supports change data capture |
| Max storage | 32 GB | Free offer limit |
| Auto-pause delay | 1 hour | The free offer doesn't let me change it; see the cost note below |
| Tags | `project=carbon-vs-capital`, `env=dev`, `owner=zef` | |

**Second database: `sqldb-etl-meta`**

This one holds the pipeline's own metadata: the control table that tells ADF what to ingest, and the audit table that records every run. I keep it apart from the research database because in a real company you never store ETL state inside a system you ingest from. Each free offer database gets its own monthly allowance, so the separation costs nothing.

| Setting | Value |
|---|---|
| Server | `sql-carboncap-dev-zm` (same server, so networking and security settings are shared) |
| Offer and tier | Free offer, General Purpose, serverless, Gen5, 2 vCores |
| Auto-pause delay | 1 hour (fixed by the free offer) |
| Tags | `project=carbon-vs-capital`, `env=dev`, `owner=zef` |

**Test:** I signed in to the portal Query editor with Entra and ran `SELECT @@VERSION, DB_NAME(), SUSER_SNAME();`. It returned Microsoft SQL Azure (RTM) 12.0.2000.8, the database `sqldb-research` and my Entra login. Used space after creation was 4.5 MB.

**Estimated cost:** $0 inside the free allowance. With the default behaviour, the database pauses until the next month instead of billing me when the allowance runs out.

> With a fixed 1 hour delay, every wake up costs at least about 1,800 vCore seconds (0.5 vCore for an hour), so 30 daily runs use roughly half of each database's 100,000 free vCore seconds. I keep scheduled ingestion to one run a day and batch my own work in the databases into single sessions.
>
> Serverless compute is billed every second on whichever is highest: the minimum vCores, the vCores in use, or memory in GB divided by 3. Each time the database wakes up, it stays online for at least the auto-pause delay, so a long delay burns the free allowance on every pipeline run. Open connections (a query editor tab, VS Code, SSMS) keep it awake.

---

## 2026-11-14: Azure Data Factory

ADF is the orchestrator. It will run one metadata driven pipeline that reads the control table in `sqldb-etl-meta` and lands every source in the `landing` container. Transformations happen in Databricks, not in ADF.

| Setting | Value | Why |
|---|---|---|
| Resource provider | `Microsoft.DataFactory` registered | Required once per subscription before creating a factory |
| Name | `adf-carboncap-dev-zm` | Globally unique; `adf-` prefix |
| Resource group | `rg-carbon-capital-dev` | |
| Region | East US 2 | Same region as storage and SQL (ADR 0001) |
| Version | V2 | |
| Git | Configured later | Linking GitHub is its own step, so I can choose the branches and root folder deliberately |
| Network | Public endpoint, managed virtual network off | A managed virtual network adds an hourly integration runtime charge |
| Integration runtime | `AutoResolveIntegrationRuntime` (Azure, public) | Shared compute managed by Azure; no machines to run |
| Encryption | Microsoft managed key | |
| Identity | System assigned managed identity (IDs on the factory's Properties page) | ADF reaches storage, Key Vault and SQL with this identity, so no keys or passwords are stored |
| Tags | `project=carbon-vs-capital`, `env=dev`, `owner=zef` | |

**Test:** ADF Studio opens, and Manage, Integration runtimes shows `AutoResolveIntegrationRuntime` as Running.

**Estimated cost:** $0 while empty. At my scale, a daily run costs cents to about $2 a month (roughly $1 per 1,000 activity runs and $0.25 per DIU hour for copies).

> I avoid Mapping Data Flows, which start a Spark cluster with at least 8 vCores. Databricks does the transformations instead.

**Access grants for the ADF managed identity** (least privilege: only what each job needs)

| Target | Grant | Why |
|---|---|---|
| `landing` container in `stcarboncapdevzm` | Storage Blob Data Contributor, scoped to the container | ADF only writes raw files to `landing`; bronze and later layers belong to Databricks |
| `kv-carboncap-dev-zm` | Key Vault Secrets User | Read secrets such as the OpenFIGI key; it can't create or change them |
| `sqldb-research` | Database user from Entra, member of `db_datareader` | ADF only reads this database (`sql/azure_sql/research/001_grant_adf_read.sql`) |
| `sqldb-etl-meta` | Database user from Entra with `SELECT` and `EXECUTE` on schema `etl` | It reads the control table and calls the procedures, but has no direct write rights, so the procedures are the only way to change the audit table or a watermark (`sql/azure_sql/etl_meta/003_grant_adf.sql`) |

**Test:** the role assignments show on the container and the vault, and `sys.database_principals` shows `adf-carboncap-dev-zm` as `EXTERNAL_USER` with the expected role and permissions in both databases.

Access to Databricks comes later, when ADF starts triggering the prices job.

**Git integration** (configured 2026-11-14)

| Setting | Value | Why |
|---|---|---|
| Repository | GitHub, `Ahsan221B/Carbon-vs-Capital` | Pipelines, datasets and linked services live in the repo as JSON, with history and pull requests |
| Collaboration branch | `main` | I build on feature branches in ADF Studio and merge through pull requests |
| Publish branch | `adf_publish` | Publishing writes ARM templates here; triggers only run published versions |
| Root folder | `/adf` | Keeps ADF's JSON separate from the rest of the project |
| Import existing resources | No | The factory was empty |
| Custom commit comment | Enabled | Each save in ADF Studio asks for a commit message |

---

## 2026-12-31: Databricks moved from trial to Premium

The trial ended on 13 October and the workspace refused to start any compute. I changed the pricing tier to Premium in place, with every other setting unchanged, and serverless compute came back within two minutes. The workspace itself has no fixed fee. I only pay while something runs.

| Setting | Before | After |
|---|---|---|
| Pricing tier | Trial | Premium |
| No public IP | Disabled | Disabled (kept on purpose, so no NAT gateway appears) |

---

## 2026-12-31: Temporary identity for the build

I needed command line access to build Phase 1 and 2. Signing in with a device code failed with error 530035, because Microsoft security defaults block that method for this directory. I kept the security defaults on and created a service principal instead.

| Setting | Value | Why |
|---|---|---|
| Name | `sp-carboncap-build` | |
| Credential | Certificate, valid until 7 January 2027 | No password to leak, and it expires on its own |
| Scope | Contributor on `rg-carbon-capital-dev` only | It can't touch anything else in the subscription |
| Data access | Key Vault Secrets Officer, Storage Blob Data Contributor on `landing`, all privileges on the `carbon_capital` catalog, `db_owner` in both databases | Needed to create tables and test the pipelines |

**To do:** delete it once the build is finished (see Teardown).

---

## 2026-12-31: Pipelines, jobs and secrets for Phase 1 and 2

**Data Factory**

| Item | Name | Notes |
|---|---|---|
| Linked services | `ls_http_public`, `ls_rest_public` | One each for every public file server and API. The address comes from the control table |
| | `ls_databricks_carboncap` | Managed identity, no token. The factory is Contributor on the workspace |
| Pipelines | `pl_refresh` | Runs ingestion, then bronze and silver |
| | `pl_ingest_master` | Reads the control table and calls one child per source type |
| | `pl_ingest_sql_table`, `pl_ingest_http_file`, `pl_ingest_rest_api`, `pl_ingest_databricks_job` | The four children |
| Triggers | `tr_daily`, `tr_weekly` | Tested, then left **stopped** so nothing runs or costs money when I am away |

**Databricks**

| Item | Name | Notes |
|---|---|---|
| Asset bundle | `databricks/databricks.yml` | Deployed with `databricks bundle deploy` |
| Jobs | `cvc-ingest-prices`, `cvc-landing-to-silver` | Serverless, no schedule. Data Factory starts them |
| Volume | `carbon_capital.bronze.checkpoints` | Auto Loader checkpoints |

**Key Vault secrets**

| Secret | Used for |
|---|---|
| `sec-user-agent` | Header for SEC, which requires a contact email. Only the two SEC sources read it |
| `public-user-agent` | Header for every other API. No personal data in it |

**Test:** on 1 January I let a scheduled trigger start `pl_refresh` for all eight sources. It finished in 27 minutes without help.

| What I checked | Result |
|---|---|
| Files that had not changed | Climate TRACE and the SEC ticker list were skipped |
| Prices | 805 rows for the ten day overlap, instead of 198,337 on the first load |
| Silver tables | Ten tables did not change at all. `company_fact` gained 3 rows and updated 18, and `company_financials_annual` followed, because three companies had filed with SEC between my two runs |
| Rerun without new data | Zero rows changed |

**Ownership:** both jobs run as my own user and I own every bronze and silver table, so nothing depends on the build identity. After a new `databricks bundle deploy` by another identity, check the "Run as" setting of the jobs.

**Estimated cost:** one full refresh is about 35 copy activities at two units for one minute, which is roughly $0.30, plus a few minutes of serverless compute. A daily refresh of the research tables and prices is a few cents plus compute.

> Data Factory bills each copy for at least one minute, however small it is. That is why SEC financials are loaded by concept and not by company (ADR 0014).

---

## 2027-01-01: Change data capture and history for Phase 3

**Before switching it on** I checked what change data capture (CDC) does to the free offer. Microsoft says that the capture scan has no effect on auto pause, and that capture stops while the database is paused. The details and my measurements are in ADR 0016.

**`sqldb-research`**

| Setting | Value | Why |
|---|---|---|
| CDC | On for `company_universe`, `portfolio_holdings` and `analyst_overrides` | Every insert, update and delete is kept with its time |
| Retention | 30 days (the default is 3) | My triggers are often stopped for weeks |
| Net changes | Off | I want every step, not only the last one |
| Gating role | None | Data Factory already has `db_datareader` |
| New table | `research.analyst_overrides` | Empty until the matching in Phase 4 |

**`sqldb-etl-meta`**

| Item | Change |
|---|---|
| `etl.source_control` | New source type `sql_cdc`. The three research tables use it, and their watermark is now a log sequence number (LSN) |

**Data Factory**

| Item | Change |
|---|---|
| `pl_ingest_sql_cdc` | New child pipeline. Full copy on the first run, changes only after that |
| `pl_ingest_master` | Calls the new child. `source_name` accepts a pattern, for example `research_%` |
| `pl_refresh` | New parameter `source_name`, so I can refresh a few sources and still run silver |
| `pl_ingest_sql_table` | No source uses it any more. I keep it for small tables without CDC |

**Databricks**

| Item | Change |
|---|---|
| Bronze | Three new tables that end in `_changes`. The two old full copy tables stay, but no longer grow |
| Silver | `company_history`, `facility_ownership_history`, `analyst_override` and `change_feed_progress` |

**Test:** I added a made up company called ZZ TEST to the research database, changed it and deleted it, and ran `pl_refresh` after each step. A made up holding and override went through the same steps.

| Step | Changes read | `company` | `company_history` |
|---|---|---|---|
| Switch from full copies to CDC | full copy, 115 rows | 0 rows changed | 115 versions |
| Insert | 1 | 1 inserted | 1 new version |
| Three updates in one batch, the last one without a real change | 3 | 1 updated | 2 new versions, 1 closed |
| Delete | 1 | 1 deleted | 1 closed |
| Rerun without changes | 0, nothing copied | 0 rows changed | 0 rows changed |
| LSN older than the retention | full copy, 115 rows | 0 rows changed | 0 rows changed |
| Copy that fails on purpose | none | not run | not run. The LSN stayed where it was, and the next run repaired it |

The test rows are gone from the research database and from the current tables. The three closed versions of ZZ TEST stay in the history with company number 116 as proof, and so do its change rows in bronze. That number will not be used again.

**Build identity:** `sp-carboncap-build` got a new certificate for this phase, valid until 7 January 2027. I destroyed its private key when the work was done.

**Estimated cost:** under $3 for the whole phase. That covers 43 pipeline runs with 20 copies, and about one hour of serverless compute. The real bill appears in Cost Management a day or two later. CDC itself is free, and a daily refresh is now cheaper, because a table without changes is no longer copied.

> The Azure API still reports an auto pause delay of 60 minutes for both databases, but `sqldb-research` paused 16 minutes after its last query. The notes from November assume an hour, so they overestimate how much of the allowance a run uses.

---

## 2027-01-01: Owner matching for Phase 4

**`sqldb-etl-meta`**

| Item | Change |
|---|---|
| `etl.source_control` | New source `gleif_children`, once a month, fetched by a Databricks job (`sql/azure_sql/etl_meta/007_gleif_children_source.sql`) |

**Databricks**

| Item | Change |
|---|---|
| Job `cvc-ingest-gleif-children` | New. Asks GLEIF for the legal entities that my companies consolidate. It uses the secret `public-user-agent`, which has no personal data. Runs as my own user |
| Job `cvc-landing-to-silver` | New third task `match_owners`, with `rapidfuzz` 4.0.1 in its environment |
| Bronze | New table `gleif_children` |
| Silver | New tables `lei_child`, `owner_company_match`, `facility_company_attribution` and `attribution_coverage`, and the view `owner_match_review` |

Data Factory needed no change. The child pipeline that starts the price job also starts the new one, because the job number is in the control table.

**Test**

| Step | Result |
|---|---|
| `pl_refresh` for `gleif_children` | 101 companies asked, 1,681 children landed. The GLEIF job took 3 minutes |
| First version of the matching | 2,754 owners, 364 accepted, 72 in review. The same rows as on my laptop |
| Rerun without changes | 0 rows changed in all four tables |
| Insert an override for the made up owner ZZ TEST Kinder Morgan Inc | It reached silver through CDC, and Duke Energy won over the automatic suggestion Kinder Morgan. No plant changed its company |
| Delete the override | The row disappeared, 1 row deleted and 0 updated, and the plants stayed as they were. Its change rows stay in bronze as proof |

**Problems on the way**

* Silver turns the placeholder name "unknown" into null, and the matching expected a text. It now reads the name from the path. The first pipeline run failed on this and its second attempt succeeded with the fix.
* The test override changed the scores of 21 other owners a little, because its name was counted among the common words. Names from overrides no longer count, and a test guards it.

**Build identity:** `sp-carboncap-build` got a new certificate for this phase, valid until 8 January 2027. I destroyed its private key when the work was done.

**Estimated cost:** under $3 for the whole phase. That covers three runs of `pl_refresh`, some single job runs and about one hour of serverless compute. The real bill appears in Cost Management a day or two later. The matching adds about a minute to every refresh, and the GLEIF job three minutes a month.

---

## 2027-01-01: Gold star schema and metrics

| Item | Change |
|---|---|
| Job `cvc-landing-to-silver` | Renamed to `cvc-landing-to-gold`, with a fourth task `gold`. The job number is the same, so Data Factory needed no change. Runs as my own user |
| Gold | New tables `dim_date`, `dim_sector`, `dim_country`, `dim_facility`, `dim_company`, `ownership_deal`, `fact_emissions_monthly`, `fact_company_financials_annual`, `fact_price_daily`, `fact_portfolio_holdings`, `metric_company_carbon_annual`, `metric_portfolio_carbon`, `metric_price_performance`, `reconciliation` and `change_feed_progress` |
| `sqldb-research` | Seven rows in `research.analyst_overrides`, from `sql/azure_sql/research/006_first_overrides.sql` |

**Test**

| Step | Result |
|---|---|
| First run of the gold task | 365,112 rows of emissions and 198,401 prices in 3 minutes. All 48 checks against silver passed |
| Rerun without changes | 0 rows changed. The two large facts were not even opened, because their change feeds were empty |
| Seven overrides in Azure SQL, then `pl_refresh` for `research_%` | 13 minutes. Only the plants of these owners were calculated again: 396 rows added, 264 updated and 528 deleted |
| Totals after the overrides | 5,734.0 Mt attributed, which is 35.4% of the scope. The same as I had expected from a simulation |

**Problems on the way**

* The gold task failed on its first start, because a shared constant pulled in the matching library, which that task doesn't have. The constant moved, and a test guards it.
* The list of deals did not arrive in Databricks. My `.gitignore` leaves out every CSV file, and both Git and the bundle follow it. The folder is an exception now.

**Build identity:** `sp-carboncap-build` got a new certificate for this phase, valid until 8 January 2027. I destroyed its private key when the work was done.

**Estimated cost:** under $3 for the whole phase. The real bill appears in Cost Management a day or two later. Gold adds about 3 minutes of serverless compute to a refresh.

---

## 2027-01-01: Snowflake

| Item | Change |
|---|---|
| Snowflake trial | Enterprise on Azure, East US 2, the same region as the lake. $400 of credits until the end of January, no payment card |
| Database and schemas | `CARBON_CAPITAL` with `STAGING` and `MARTS`, 7 days of Time Travel in `MARTS` (`sql/snowflake/01_foundation.sql`) |
| Warehouse | `CARBON_WH`, extra small, sleeps after 60 seconds |
| Limit | Resource monitor `CARBON_MONITOR`, 20 credits in total, stops the warehouses at 100% |
| Roles and users | `CARBON_LOADER` and `CARBON_REPORTER`, each with a service user that signs in with a key (`sql/snowflake/02_access.sql`) |
| Views | Ten reporting views (`sql/snowflake/03_views.sql`) |
| Key Vault | New secrets `snowflake-loader-private-key`, `snowflake-reporter-private-key` and `snowflake-account` |
| Job `cvc-gold-to-snowflake` | New, started by hand. Loads 13 gold tables and compares them with gold. Runs as my own user |
| `sqldb-research` | Eighth row in `research.analyst_overrides`, from `sql/azure_sql/research/007_fairless_override.sql` |

**Test**

| Step | Result |
|---|---|
| Eighth override, then `pl_refresh` for `research_%` | 16 minutes. All 48 checks passed. 66 rows of emissions moved from Alliant to Vistra, and the total stayed at 5,734.0 Mt |
| First load | 773,113 rows in 13 tables in under 3 minutes. All 18 checks against gold passed |
| Second load | All 13 tables skipped |
| Forced load | Every row compared, 0 changed |
| Research questions 1 to 4 | The same rows in Databricks and in Snowflake |
| Loader creates a schema or a role | Refused |
| Report user reads a view | Works |
| Report user reads a table or deletes rows | Refused |

**Problems on the way**

* My first warehouse became an adaptive one, without a size and without auto suspend, although I had set both. The documentation calls the standard type the default, but not on this account. The script now names the type.
* The Spark connector refuses a private key that still has its first and last line.
* A filter on a date didn't make my practice query read less, because that table is sorted by order number. A filter on the order number read 3 of 116 partitions.

**Cost:** 0.27 credits by the evening, which is less than a dollar of the trial. In Azure about one hour of serverless compute, estimated at under $3.

---

## Known limitations (development environment)

- LRS only. Bronze contains data that can't be recreated later (CDC history, daily price snapshots); production would use ZRS or GZRS.
- No private endpoints; the storage account is reachable over the public internet (authentication still required).
- Defender for Storage is off.
- Storage account key access is still enabled.
- Key Vault is reachable over the public internet (no private endpoint); purge protection is off.
- Databricks workspace deployed without secure cluster connectivity (no NAT gateway, to avoid ~$30+/month);
  classic cluster nodes get public IP addresses, still behind network security rules.
- Unity Catalog file events not configured; Auto Loader uses directory listing.
- The access connector has account-wide Storage Blob Data Contributor; fine-grained access is enforced by Unity Catalog.
- The AzureDatabricks app can read every secret in the vault (acceptable: the vault is dedicated to this project).
- Classic VM sizes are restricted for this subscription in East US 2; development runs on serverless until lifted (ADR 0008 update).
- The cluster policy is a guardrail against mistakes; a workspace admin can still create clusters outside it.
- Azure SQL uses a public endpoint with "Allow Azure services" switched on, so ADF's shared integration runtime can reach it; Entra only authentication is the gate. Production would use a private endpoint.
- CDC history older than 30 days is gone from the source, and a new column in a source table needs a second capture instance (ADR 0016).
- There is no failure alert yet. It needs the `Microsoft.Insights` resource provider, which has to be registered once by the subscription owner.
- The free Azure SQL database keeps 7 days of point in time restore on locally redundant backup storage, with no long term retention.

## Teardown

- **Everything:** delete `rg-carbon-capital-dev`. Soft-deleted blobs are kept (and billed) for 7 days.
- **Budget:** lives at billing-account scope, so delete it separately in Cost Management.
- A deleted Key Vault stays soft-deleted for 7 days and its name stays reserved. To reuse the name
  sooner, purge it: Key Vaults → Manage deleted vaults → Purge.
- Deleting the Databricks workspace also deletes its managed resource group.
- **Build identity:** delete `sp-carboncap-build` in Entra ID, App registrations. Its database users can be removed with `DROP USER [sp-carboncap-build]` in both databases.
- **Data Factory:** stop any triggers, then delete `adf-carboncap-dev-zm`. Its managed identity and role assignments go with it.
- **Azure SQL:** delete the databases, then the logical server. A free offer database can be recreated later as long as the subscription stays under 10 free databases in the same region.
