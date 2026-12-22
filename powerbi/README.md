# Power BI handoff — starter model, not an executed report

The local phase-1 pipeline produces UTF-8 CSV files in `output/bi`; the phase-2 incremental warehouse exports to `output/platform/bi` using `python -m fdp.platform export`. Phase-2 monitoring totals are 115 matches and 289 final-score goals across two competitions; all example Phase-1 reconciliation totals below are World Cup-only. For spatial visuals filter x/y and end coordinates to nominal bounds (0–120, 0–80); marginal values remain in the warehouse. Import using Power Query; the DAX and relationship specifications below are **initial templates that have not yet been executed in Power BI Desktop**. No PBIX, PBIP or service deployment is claimed.

## Setup

1. Run `python -m fdp run` and confirm quality PASS.
2. Import `dim_match`, `dim_team`, `dim_player`, `dim_event_type`, `fact_team_match`, `fact_player_match`, and optionally `fact_event`. Set ID and count columns to whole number, match_date to Date, xG to decimal; shot_xg in raw events is nullable. Use comma separator and UTF-8 encoding, English (United States) locale for dot-decimal numeric CSVs. `bridge_match_player` is optional roster analysis, kept separate from other facts.
3. Create single-direction one-to-many relationships **from dimensions to facts**. Do not automatically relate fact tables to one another.

| Dimension | Fact(s) | Key |
|---|---|---|
| dim_match | fact_team_match, fact_player_match, fact_event | match_id |
| dim_team | fact_team_match, fact_player_match, fact_event | team_id |
| dim_player | fact_player_match, fact_event | player_id |
| dim_event_type | fact_event | event_type_id |

Do not link `dim_team` to `dim_match.home_team_id` / `away_team_id` as active relationships in this model; this can create ambiguous filter paths. The optional opposing team can use a separate role-playing dimension linked to opponent_team_id. Match and team dimensions filter the two performance marts independently. A player filter does not filter team-level metrics. Avoid using event-derived and aggregate measures jointly without respecting each grain. All event-detail measures for performance should filter period < 5.

Use [Microsoft dimensional-model tutorial](https://learn.microsoft.com/en-us/power-bi/create-reports/desktop-dimensional-model-report) as implementation reference.

## Suggested report pages

1. **Data Operations:** 64 matches / 130 sources / 21 checks, snapshot provenance, run version.
2. **Competition Overview:** matches, goals, shots, xG, weighted pass precision; team and stage slicers.
3. **Team Performance:** one team across matches, goals versus xG, chance creation and match flow.
4. **Player Explorer:** shots, xG, passes and pressures from the player-match table. Explicitly label appearances as "matches with events", not minutes or per-90.
5. **Event Detail:** optional filters by event type, period, team and player.

Reconcile unfiltered totals against `snapshot/quality_report.json`: 64 matches, 172 goals, 1,453 shots, 68,515 passes, 56,346 completed passes and 155.899 rounded xG. No shoot-out actions included in performance marts. Add the StatsBomb attribution and logo before presenting the report.

Starter measures: [measures.dax](measures.dax). Reusable CSV function: [load_csv.pq](load_csv.pq).
