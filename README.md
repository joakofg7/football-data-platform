# Football Data Platform

**A reproducible event-data warehouse for football analytics.** Independent educational portfolio project by Joaquín Ferraro Gutiérrez.

[Read in Spanish](README_ES.md) · [Data model](docs/model.md) · [Power BI setup](powerbi/README.md) · [Validation snapshot](snapshot/quality_report.json)

![StatsBomb source attribution](assets/statsbomb-logo-compact.png)

Data: [StatsBomb Open Data](https://github.com/hudl/open-data). No affiliation or endorsement. See [source and data terms](docs/data_source.md).

## Phase 5 — browser-based analytical demo

A self-contained bilingual HTML dashboard (four interactive views, tournament/stage filtering, team rankings and curated top-12 player analyses). Generated from the validated private CSV export; published content is limited to derived summary analysis and global quality evidence, with StatsBomb attribution. No credentials, raw events, player-match or team-match CSVs, external dependencies or Power BI Service required.

[Demo source / rendered HTML](docs/index.html) · [Reproduction and publication](docs/web_demo.md) · [Validation](snapshot/phase5/validation.json)

## Phase 4 — local Power BI project

**V2 opened in Power BI Desktop and all four pages rendered; the user confirmed the displayed headline totals. V3 table binding correction awaits Desktop recheck.** Four English-language report pages with native slicers, nine Import tables, five relationships, 34 DAX measures, Football Intelligence theme and source attribution. The nine curated CSVs reconcile against the validated two-tournament warehouse. The official Microsoft authoring CLI passed report-definition validation; no Azure account, Power BI Service deployment or PBIX is assumed.

[Local BI architecture and reproduction](docs/powerbi_local.md) · [Spanish guide](docs/powerbi_local_ES.md) · [Validation evidence](snapshot/phase4/validation.json)

```bash
npm install -g @microsoft/powerbi-report-authoring-cli@0.5.0
python -m fdp.powerbi --warehouse output/platform --out output/powerbi-local
```

The generated private bundle uses a configurable local data folder; open the PBIP in current Power BI Desktop on Windows after configuring it. The source project generator and aggregate evidence are public, not the player/team CSVs, cached model or database. The Azure alternative below remains opt-in and undeployed.

## Phase 3 — cloud-ready private checkpoint layer (local validation)

**Implemented, not deployed to Azure.** A private Azure Blob adapter, Bicep infrastructure template, main-branch OIDC identity, opt-in manual cloud workflow and Power Query handoff. Immutable generations contain compressed SQLite backups and curated BI CSVs; SHA-256 verification and a conditional ETag publication guard protect the committed snapshot. No paid resources have been provisioned; Azure and Power BI need live acceptance testing.

[Cloud architecture and deployment](docs/cloud.md) · [Spanish guide](docs/cloud_ES.md) · [Local validation](snapshot/phase3/local_validation.json) · [Power BI connector](powerbi/README.md#phase-3-private-azure-cloud-source)

```bash
python -m fdp.cloud refresh --local-store output/cloud-store
python -m fdp.cloud verify --local-store output/cloud-store
```

The repository contains code and aggregate test evidence only. Any real deployment requires a personal subscription, permission to store the data privately, and a cost review. Cloud workflow does not run on push or on a schedule.

## Phase 2 — incremental warehouse and operational monitoring

**Executed locally on both real competitions:** 115 matches, 44 distinct national teams, 422,561 recorded events, 234 source files, 29/29 quality checks and 27/27 automated tests. One marginal out-of-pitch coordinate produces a documented, non-blocking warning. No-op refreshes retained every match; a controlled source failure and retry are recorded in the ledger.

[Technical operations guide](docs/operations.md) · [Monitoring evidence](snapshot/phase2/monitoring.json) · [Download/open the bilingual HTML monitor](snapshot/phase2/monitoring.html) · [Test results](snapshot/phase2/test_results.txt)

```bash
python -m fdp.platform run --raw data/raw/world-cup
python -m fdp.platform run --raw data/raw/world-cup --offline
python -m fdp.platform run --config configs/euro-2024.json --raw data/raw/euro
python -m fdp.platform run --config configs/euro-2024.json --raw data/raw/euro --offline
python -m fdp.platform export
python -m fdp.monitor
```

Phase 2 preserves Phase 1's standalone CLI. The automated workflow validates the two-partition warehouse on main pushes and manual dispatch, exporting only aggregate monitor evidence. GitHub runners are ephemeral; Phase 3 adds the checkpoint protocol and infrastructure template, with hosted deployment and Power BI still pending.

## Phase 1 — implemented and executed

A pinned historical snapshot of the 2022 men's FIFA World Cup. This is **not live data**, not a direct StatsBomb API connection and not a club deployment.

| Coverage / validation | Result |
|---|---:|
| Matches | 64 |
| National teams | 32 |
| Recorded events (all periods) | 234,637 |
| Regulation and extra-time events | 234,531 |
| Shoot-out events retained separately | 106 |
| Players in source rosters | 829 |
| Team-match rows | 128 |
| Player-match rows with events (periods 1–4) | 1,996 |
| Upstream JSON files (including inventory) | 130 |
| Quality checks | 21/21 |
| Automated unit and real-snapshot tests | 14/14 |

Actual run: see [quality report](snapshot/quality_report.json), [test log](snapshot/test_results.txt), and [rebuild verification](snapshot/rebuild_verification.txt). Source snapshot pinned to the revision in [source.json](source.json).

## Architecture

```mermaid
flowchart LR
   A[StatsBomb JSON at pinned Git commit] --> B[Bronze: verified local cache]
   B --> C[Silver: typed relational SQLite]
   C --> D{21 quality checks}
   D -->|Pass| E[Gold: team-match and player-match SQL marts]
   E --> F[CSV exports and Power BI model template]
   D -->|Fail| G[Quality report; do not promote warehouse]
```

- **Bronze:** source inventory, 64 event files, 64 lineup files, SHA-256, retrieval timestamp; resumable downloads and retries.
- **Silver:** dimensional tables, roster bridge, normalized event fact; primary/foreign keys and a rebuild into a temporary database.
- **Gold:** SQL views and UTF-8 CSVs, separate event detail. Period 5 excluded from aggregate performance metrics.
- **Validation:** coverage, referential integrity, event count reconciliation, shot xG checks, pass completion, score reconciliation including own goals.

## Run locally

Python 3.11+ (tested with Python 3.12); standard library only. Internet access required for initial acquisition (~201 MB JSON). Allow at least 500 MB of free disk space. No API credentials.

```bash
python -m fdp run
python -m unittest discover -s tests -v
```

Run full integration checks after building:

```bash
FDP_REAL_DATA=1 python -m unittest discover -s tests -v
```

PowerShell:

```powershell
$env:FDP_REAL_DATA="1"
python -m unittest discover -s tests -v
```

Separate stages: `python -m fdp fetch`, `python -m fdp verify`, `python -m fdp build`. Use `--skip-event-csv` for aggregate-only CSV exports (the SQLite database still retains all events). `--refresh` fetches the same pinned revision, not newer live fixtures. `--raw` and `--out` select alternative directories; the included real integration tests expect the default paths.

### Outputs (generated locally, intentionally not committed)

- `data/raw/manifest.json`: source hashes and retrieval metadata.
- `output/football.sqlite`: relational warehouse.
- `output/quality_report.json`: validation audit and coverage.
- `output/bi/`: dimensions, roster bridge, team-match, player-match, event detail and provenance CSVs.

A failed quality gate leaves the prior database in place and writes a failing report; check the command's exit code and report before consuming outputs. A failed transfer can be resumed. The warehouse rebuild is deterministic in analytical outputs, not yet an incremental merge into a persistent cloud warehouse.

## Roadmap

1. **Phase 1**: source, warehouse, validated analytical exports — complete locally.
2. **Phase 2**: incremental competition-season loading, transactional quality gates, operational history, bilingual local monitor and automated CI configuration — complete locally.
3. **Phase 3**: cloud-ready private Blob Storage, OIDC, generation checkpointing and local protocol validation; actual Azure deployment pending.
4. **Phase 4**: local PBIP report/model, real export and CLI validation complete; V2 rendering confirmed by user screenshots; V3 table correction pending recheck. No PBIX or service deployment.
5. Portfolio case study on Framer, once the implementation is mature.

No private football-club data is used. Raw datasets, event exports and database outputs remain local; they can be independently regenerated from the original source.
