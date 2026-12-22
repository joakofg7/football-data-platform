# Phase 3 — private, low-cost Azure architecture

**Status: implementation and local protocol validation; Azure account not provisioned.** The REST adapter has mocked contract tests, not live Azure tests. Bicep is a deployment template; the Power BI M files are handoff code, not a running semantic model. No club tenant, credentials or resources are used.

## Architecture

```mermaid
flowchart LR
  A[StatsBomb pinned JSON] --> G[GitHub Actions manual run]
  S[(Private fdp-state)] -->|Restore and SHA-256 verify| G
  G --> P[Python incremental SQLite + quality gate]
  P -->|Validated SQLite backups gzip| S
  P -->|Dimensions + analytics CSV| B[(Private fdp-bi)]
  B --> C{CAS current.json}
  S --> C
  C -->|Committed generation| BI[Power BI Import]
  G <-->|OIDC / Entra token| I[Managed identity]
```

Azure StorageV2 Standard LRS, hot tier; no cloud compute instance or database service. GitHub-hosted compute is ephemeral and reconstructs the existing validated state. It fetches the two pinned source snapshots into ephemeral local cache; uploads **no original JSON**, no event CSV and no data artifacts to GitHub. All warehouse and derived data stay private. The SQLite backup still contains normalized events, so the state container must not be shared. Review [provider terms](data_source.md) before uploading any data; only use personal resources and educational permitted usage.

The immutable generation contains two gzip SQLite backups (warehouse and operational ledger), ten CSVs plus export manifest in the BI container, and an immutable checkpoint manifest. Each artifact has size and SHA-256. The generation's `checkpoint.json` is uploaded first; the one authoritative `fdp-bi/current.json` is updated only after all files succeed, with If-None-Match or If-Match. Both partitions must succeed before publishing, so a failed run cannot partially update the cloud snapshot. Azure supplies ETags and evaluates the headers atomically. Concurrent stale writers fail; orphan objects can remain but are not current. A failed/interrupted job is visible in Actions logs; failed unpublished attempt logs are **not** added to the committed ledger. A no-op refresh creates a new generation (including updated ledger), even when analytical facts did not change.

SQLite backup uses the SQLite online backup API to include committed WAL changes; the refresh working directory is isolated. The restore verifies both backup files before continuing. `verify` independently restores the state and checks BI file hashes and shared warehouse run ID. Historical generations can be verified; automatic pointer rollback is not implemented. Keep the current generation, any pinned BI generation, and at least one previous validated generation. Do not apply a blanket age-based deletion policy to generation paths: it could delete a valid current checkpoint. Review orphans and old generations manually; soft-deleted blobs may be billed during the seven-day recovery period.

## Rehearse locally, with no Azure service

```bash
python -m fdp.cloud refresh --local-store output/cloud-store
python -m fdp.cloud verify --local-store output/cloud-store
python -m fdp.cloud refresh --local-store output/cloud-store --offline
python -m fdp.cloud verify --local-store output/cloud-store
python -m unittest discover -s tests -v
```

Use `--world-cup-raw` and `--euro-raw` to point at existing verified files. Use `verify --generation <generation>` to verify an immutable historical checkpoint. The local adapter tests the protocol; it is not Azurite or a live Microsoft service. If a local process is killed mid-write, a stale .lock directory can remain; remove only after checking no writer is running.

## Deployment checklist (owner approval required)

1. Use a personal Azure subscription, never a football-club or employer account. Review the [Azure calculator](https://azure.microsoft.com/pricing/calculator/) using Storage Accounts, Hot, LRS, West Europe and actual planned retention. Establish a small cost budget/alert; an Azure budget does not stop spend automatically. Do not enable billing resources until you accept their costs.
2. Install Azure CLI/Bicep, authenticate locally and select the **personal** subscription explicitly. Use a unique new resource group and globally unique storage name (3–24 lowercase letters/digits). The owner needs permission to create resources and role assignments.
3. Preview Bicep; only after approval execute deployment. Example Bash commands (replace placeholders):

```bash
az login
az account set --subscription "PERSONAL_SUBSCRIPTION_ID"
az account show --query "{name:name,tenant:tenantId}" -o table
az group create --name rg-fdp-personal --location westeurope
az deployment group what-if --resource-group rg-fdp-personal --template-file infra/main.bicep \
  --parameters storageAccountName=YOUR_UNIQUE_STORAGE_NAME
# After reviewing preview and costs:
az deployment group create --resource-group rg-fdp-personal --template-file infra/main.bicep \
  --parameters storageAccountName=YOUR_UNIQUE_STORAGE_NAME
```

The optional `powerBiReaderObjectId` Bicep parameter grants your personal Entra user **Storage Blob Data Reader** on the BI container only. Omit it until you know which organizational account Power BI will use. Bicep creates two private containers, a user-assigned managed identity and a federated credential restricted to this repository's main branch. The identity has Blob Data Contributor on the two designated containers only; no subscription Contributor/Owner or account keys. HTTPS, TLS 1.2+, anonymous blob and shared-key authorization disabled. The public network endpoint is necessary for hosted runners and Power BI, but data access requires Entra authorization. This is not a private-network/VNet setup.

4. In GitHub repo Settings → Secrets and variables → Actions:
   - Secrets: `AZURE_CLIENT_ID` = deployment output githubClientId; `AZURE_TENANT_ID` = tenantId. These are identifiers, not client secrets. No storage keys, passwords, SAS tokens or service principal secrets.
   - Variables: `FDP_STORAGE_ACCOUNT` = deployment output storageAccount; set `FDP_AZURE_ENABLED` = `true` only after review.
5. Protect main against unreviewed changes to the deployment workflow. Wait for role assignments to propagate. Open Actions → **Azure private warehouse refresh** → Run workflow, branch main, explicitly confirm personal Azure and costs. No push, pull request or schedule can invoke the cloud workflow.
6. Verify job summary, both containers and current generation. Compare 115 matches, 422,561 events, 29/29 checks to the local reference. Repeat manually and verify zero added/updated/removed matches. Do not enable periodic execution for these static historical competitions.
7. Connect Power BI using [private cloud setup](../powerbi/README.md#phase-3-private-azure-cloud-source). Validate account permissions and model refresh on desktop before any web/service publication. Never use Publish to web with these files.

## Cost model and trade-offs

Actual charges depend on region, offer, retention, storage volume, transfers, API requests, taxes and exchange rate. Azure may bill even when no job executes because data persists. GitHub-hosted standard runners for public repositories are generally free subject to current GitHub terms/limits; confirm your account, and Power BI Desktop vs Power BI Service sharing/licensing separately. Do not purchase Power BI Pro or Fabric capacity just for this project.

For a verified generation, use the measured compressed bytes in `snapshot/phase3/local_validation.json` to estimate retained capacity: bytes / 1e9 × retained generations. A monthly cost estimate = average GB stored × applicable rate + operations + applicable egress + taxes. Measured local checkpoint bytes are not a cloud bill. No guaranteed free tier or exact monthly price is claimed. Start with manual refresh and a few generations, then inspect Cost Management. Delete the dedicated resource group only if you intend to remove the whole personal project and have necessary backups.

References: [Azure REST authorization](https://learn.microsoft.com/rest/api/storageservices/authorize-with-azure-active-directory), [conditional concurrency](https://learn.microsoft.com/azure/storage/blobs/concurrency-manage), [OIDC from GitHub Actions](https://learn.microsoft.com/azure/developer/github/connect-from-azure-openid-connect), [storage cost planning](https://learn.microsoft.com/azure/storage/common/storage-plan-manage-costs), [Azure Blob Power Query connector](https://learn.microsoft.com/power-query/connectors/azure-blob-storage).
