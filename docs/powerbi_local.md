# Phase 4 — Power BI Desktop local report

**Status: source PBIP/PBIR project generated; official authoring CLI validation and real-data export reconciled. V2 Desktop import and rendering confirmed by user screenshots; V3 table-field correction pending retest.** No Azure, Microsoft Fabric capacity or Power BI Service is required.

## Why this architecture

The project uses the existing verified two-partition SQLite warehouse; a new program exports a consistent private nine-table BI snapshot, writes a local semantic model (TMSL) and generates a four-page enhanced Power BI Report definition (PBIR) using native visuals. The report opens through a `.pbip` project, which references the local `.SemanticModel` by relative path. The model uses an explicit local-folder Power Query text parameter rather than shared keys or URLs. The original Azure adapter/template remains available, **disabled**. No dashboard is deployed publicly.

- **Football pages:** competition overview, team performance and player explorer; field-bound slicers for tournament, stage, selection, and player where relevant. Measures and visuals respect fact grain.
- **Operations:** global source coverage, quality gate, warning count and pipeline ledger, intentionally not affected by player/team slicers.
- **Theme:** dark teal and lime accent matching Football Intelligence; StatsBomb attribution and logo; English labels.
- **Semantic model:** nine Import tables, five active single-direction many-to-one relationships; 34 DAX measures. No fact-to-fact relationships. Player-match counts represent matches with recorded player events, not minutes or official appearances. xG is provider shot xG; shot goals minus xG excludes own goals; pass completion is weighted (completed / attempted).

## Reproduce locally

Install Python 3.11+ and Node.js 20+ (tested with Python 3.12 and official authoring CLI 0.5.0). Run the existing pipeline and the report generator (no subscription). The npm dependency generates/validates PBIR source and is not required for opening the delivered report:

```bash
python -m fdp.platform run --raw data/raw/world-cup
python -m fdp.platform run --config configs/euro-2024.json --raw data/raw/euro
npm install -g @microsoft/powerbi-report-authoring-cli@0.5.0
python -m fdp.powerbi --warehouse output/platform --out output/powerbi-local
```

The build produces `data/` with private curated CSVs and SHA-256 manifest, `project/` containing the PBIP/report/semantic model definitions, `Preparar.cmd`, `prepare_local.py`, an ES quick-start guide, and validation evidence. It refuses to overwrite an existing report. On Windows, fully extract the package, run `Preparar.cmd` to verify local CSV hashes and configure the folder parameter, then open `project/FootballDataPlatform.pbip` in an up-to-date **Power BI Desktop**. Alternatively use `python prepare_local.py` or change the text parameter `DataFolder` to the absolute data directory. Press Refresh and apply changes. If project/enhanced format options are still preview features in the installed version, enable them in Desktop and restart. Save as PBIX only after first successful refresh if a standalone file is preferred.

Do not run the preparer while the project is open. The PowerShell wrapper was authored for Windows but not executed here; the Python equivalent has been tested. Python package generator can be used without signing in to Azure. For a refreshed dataset, regenerate into a new directory and point the existing user-edited report at the new data directory (do not overwrite the user-edited report).

## Acceptance checks

Unfiltered football pages: 115 matches, 44 selections, 289 goals, 2,769 shots, 276.712512 xG, 83.1025% weighted pass completion; 3,587 player-match rows, 1,023 players with events (1,259 rostered). Operations page: 422,561 source events including shoot-outs, 234 files, 29/29 checks with one documented nonblocking warning. Check that filtering the 2022 tournament returns 64 matches / 172 goals and Euro 2024 returns 51 matches / 117 goals. Pick a team, then a player on Player explorer: player metrics must respond, whereas team-level metrics must never be treated as player metrics. Check cards and table labels at fit-to-page; narrow tables can be scrolled.

The CSV export validates row grain, dimension references, score reconciliation, source coverage, quality and type conversions before packaging. The project generator verifies model references, relationship declarations, DAX column/measure name references (static only), visual bindings and non-overlapping in-bounds positions. The generator also rejects case-insensitive duplicate semantic-model names and duplicate visual IDs. The first Desktop opening exposed a measure/column collision in Snapshot; the measure is now Source file count, and the Competition overview stage slicer and chart have distinct IDs. The official CLI checks the report definition. `snapshot/phase4/validation.json` contains aggregate evidence. No live Power Query, DAX engine or Power BI Desktop runtime/rendering is available in this environment, so first-load issues may need adjustment on Windows. Do not claim PBIX, deployed refresh or browser embedding until tested.

## Privacy and portfolio

Source: [StatsBomb Open Data](https://github.com/hudl/open-data). No affiliation or endorsement. See [data terms](data_source.md). Source JSON, local data, generated private PBIP bundle, CSVs, SQLite and PBIX are not stored in GitHub; the repository contains the generator, tests, theme definitions in code and aggregate evidence only. Do not publish the data, PBIX or cached model publicly without confirming source permissions. Power BI Service sharing/licensing is separate; never use Publish to web with private detail. The Framer case study can use an appropriate aggregate-only presentation or reviewed screenshots once Desktop acceptance is complete.

Official documentation: [PBIP projects](https://learn.microsoft.com/power-bi/developer/projects/projects-overview), [PBIR report format](https://learn.microsoft.com/power-bi/developer/projects/projects-report), [semantic model folder](https://learn.microsoft.com/power-bi/developer/projects/projects-dataset), [Power BI Desktop](https://learn.microsoft.com/power-bi/fundamentals/desktop-get-the-desktop).

V2 screenshots from the Windows run showed all four pages and expected headline totals, but flat tables displayed only dimension fields. V3 removes mixed active hierarchy markers from flat table projections following the official table template. The static report definition passes; actual table rendering, slicer response and PBIX save still require Windows acceptance.
