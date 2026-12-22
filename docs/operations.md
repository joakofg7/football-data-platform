# Phase 2 — incremental warehouse and operations
[Español](operations_ES.md) · [Local monitor snapshot](../snapshot/phase2/monitoring.html) · [Machine-readable evidence](../snapshot/phase2/monitoring.json)

## Scope
Two deliberately pinned historical snapshots from StatsBomb Open Data, World Cup 2022 and UEFA Euro 2024. The phase-1 single-competition CLI remains available. The phase-2 warehouse is separate (`output/platform/warehouse.sqlite`), so no implicit replacement of phase-1 outputs occurs.

| Metric | Verified local result |
|---|---:|
| World Cup matches | 64 |
| Euro matches | 51 |
| Total matches | 115 |
| Unique teams across both | 44 |
| Event records | 422,561 |
| Team-match rows | 230 |
| Rostered player IDs across both | 1,259 |
| Player-match rows with events (periods 1–4) | 3,587 |
| Source file records | 234 |
| Quality checks | 29/29 |
| Non-blocking warnings | 1 event |
| Automated synthetic and real tests | 27/27 |

## Run
From the repository root (Python 3.11+, no third-party packages):
```bash
python -m fdp.platform run --raw data/raw/world-cup
python -m fdp.platform run --raw data/raw/world-cup --offline
python -m fdp.platform run --config configs/euro-2024.json --raw data/raw/euro
python -m fdp.platform run --config configs/euro-2024.json --raw data/raw/euro --offline
python -m fdp.platform export
python -m fdp.monitor
python -m fdp.platform status
```
Without `--raw`, raw paths are separated by competition-season and source revision. After a successful load, open the generated `output/platform/monitoring.html` in a browser. `--offline` both skips network acquisition and requires an intact manifest. `--config` takes a pinned source configuration. Allow at least 1 GB disk for both raw caches, warehouse and SQLite temporary files. Export includes aggregate facts, dimensions and lineage; use `--include-events` only if you need local event detail.

## Incremental strategy
1. Download/resume each pinned immutable source. Validate the original files against SHA-256 manifest.
2. Scope ingestion by `competition_id-season_id`; compute each match fingerprint from canonical fixture metadata, event hash, lineup hash and transform schema version.
3. Insert new matches; unchanged matches do not undergo fact transformation or replacement; replace changed matches in the same SQL transaction. By default reject missing match IDs; `--allow-removals` explicitly allows removal **only** in the selected partition. Match ID collisions across partitions are rejected.
4. Validate coverage by partition, referential integrity, source-event reconciliation, roster counts, duplicate keys, goals, xG, passes and all performance marts; only commit on success. A rejected load leaves the prior warehouse.
5. Store partition revision, file provenance and match fingerprints. Persist operational telemetry in a separate SQLite ledger (`operations.sqlite`), including UTC start/end, stage timings, run status, row-change counts, quality results and failure messages. A committed-run ID in the warehouse allows the monitor to detect an inconsistent ledger (e.g. process interruption between database commit and ledger update).
6. Export a consistent SQL read snapshot and checksummed BI file manifest. The export directory is generated locally rather than a cloud service.

The no-op still validates input hashes and executes the quality gate. There is no claim of zero I/O. Use a single local orchestration process at a time; SQLite serializes writes, but the JSON and BI export folders are not a concurrent multi-worker publication service. Interruptions can leave a RUNNING ledger entry; inspect reconciliation before retrying. Changing transformation semantics requires bumping the schema version and a deliberate rebuild/migration. Full cloud persistent storage and scheduling are later phases.

## Evidence and a real edge case
Actual runs in the local monitor: initial insertion of 64 World Cup matches, unchanged 64, insertion of 51 Euro matches, unchanged 51, deliberately failed offline acquisition (missing test source) and successful retry with unchanged 51. The synthetic suite additionally verifies replacing an existing match, revision changes with unchanged facts, scoped deletion, cross-partition ID collisions and quality rollback.

During the strict-schema development run, a Euro shot was reported at x=120.1 on the normalized 120×80 coordinate grid. The constraint rejected the load, and the 64-match warehouse remained valid. [Evidence of that failed attempt](../snapshot/phase2/strict_coordinate_rejection.json). The revised explicit policy keeps original values and accepts only up to 0.5 units outside the nominal range (no clipping); a non-blocking warning reports marginal coordinates. More severe deviations or incomplete coordinate pairs still fail. This tolerance is a project validation decision, not a StatsBomb specification. Exclude out-of-field points in pitch plots.

## Automation
GitHub Actions runs unit tests for pushes and pull requests. A push to main or a manual dispatch with full_snapshot enabled runs the two-partition ingest, two no-op checks, integration tests, BI export and offline monitor. Only aggregate monitoring JSON/HTML are uploaded as artifacts; raw data, databases, event exports and player tables remain local to the runner and are not committed. CI starts from a clean ephemeral runner; incremental persistence is demonstrated **within** the run, not between GitHub runs. Pinned historic inputs do not need a periodic live refresh. Extended orchestration and durable hosted state are planned for Azure.

[GitHub Actions workflow](../.github/workflows/ci.yml) · [Provider attribution and terms](data_source.md).
