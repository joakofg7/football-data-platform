# Relational model and metric definitions

## Grain and keys

| Table / view | Grain | Key |
|---|---|---|
| dim_match | one match | match_id |
| dim_team | one source team | team_id |
| dim_player | one source player | player_id |
| dim_event_type | one event type | event_type_id |
| bridge_match_team | one team in one match | match_id, team_id |
| bridge_match_player | one rostered player for one match-team | match_id, team_id, player_id |
| fact_event | one StatsBomb event | event_id; alternate match_id + event_index |
| fact_team_match | one team in one match | match_id, team_id |
| fact_player_match | one player with events in a match-team, periods 1–4 | match_id, team_id, player_id |
| source_file | one input file | path |

```mermaid
erDiagram
  DIM_MATCH ||--o{ BRIDGE_MATCH_TEAM : contains
  DIM_TEAM ||--o{ BRIDGE_MATCH_TEAM : participates
  BRIDGE_MATCH_TEAM ||--o{ BRIDGE_MATCH_PLAYER : roster
  DIM_PLAYER ||--o{ BRIDGE_MATCH_PLAYER : identified_by
  BRIDGE_MATCH_TEAM ||--o{ FACT_EVENT : records
  BRIDGE_MATCH_PLAYER o|--o{ FACT_EVENT : attributed_to
  DIM_EVENT_TYPE ||--o{ FACT_EVENT : classifies
  DIM_MATCH ||--o{ FACT_TEAM_MATCH : aggregates
  DIM_TEAM ||--o{ FACT_TEAM_MATCH : aggregates
  DIM_MATCH ||--o{ FACT_PLAYER_MATCH : aggregates
  DIM_TEAM ||--o{ FACT_PLAYER_MATCH : aggregates
  DIM_PLAYER ||--o{ FACT_PLAYER_MATCH : aggregates
```

Event types and identifiers are supplied by StatsBomb. The event fact preserves match, index, period, period-relative timestamp, minute, second, team, player (nullable), possession number and team, play pattern, position, coordinates, duration, pressure flag, outcome, pass completion, xG and shot goal flag. Shot end-location z is not modelled. The clock field is **not** a UTC timestamp. Kick-off is source local time, not inferred UTC. Event index defines sequence. Possession ID is match-scoped.

## Definitions

- **Events:** all recorded event rows in periods 1–4 for marts, including administrative annotations. Not all are on-ball actions. Detail retains period 5.
- **Shots:** source event type Shot. xG is the provider's per-shot value; summation is descriptive, not an independently trained model.
- **Passes:** event type Pass. Completed when the source has no pass outcome field. A recorded failure outcome is incomplete. Precision = SUM(completed) / SUM(attempted), never average per-match percentages.
- **Pressures/carries:** count of the corresponding event type, not physical tracking measurements.
- **Goals:** source final score excluding shoot-out, validated against Shot Goal + Own Goal For. Penalty kicks in regulation/extra time are included; shoot-out events excluded. Player-level shot goals intentionally do not allocate own goals.
- **Roster vs appearances:** roster includes unused players. Player-match mart contains players with at least one attributed event; does not establish exact minutes played. No per-90 metrics in phase 1.
- **Missing values:** absent player/location/outcome remain NULL. No imputed positions or invented zero xG for non-shots in event detail; aggregation uses 0 for absent xG.
- **Coordinate system:** source normalised pitch (120×80). No inferred physical displacement without calibration.
- **Event coverage:** historical data, source version pinned. Data may contain recording omissions; check definitions before comparing other providers.

## Example queries (SQLite)

```sql
SELECT t.team_name, COUNT(*) AS matches,
       SUM(f.goals) AS goals, ROUND(SUM(f.xg),2) AS xg,
       ROUND(100.0*SUM(f.passes_completed)/NULLIF(SUM(f.passes_attempted),0),2) AS pass_pct
FROM fact_team_match f JOIN dim_team t USING(team_id)
GROUP BY t.team_id,t.team_name ORDER BY xg DESC;
```

```sql
SELECT p.player_name, COUNT(*) AS matches_with_events,
       SUM(f.shots) AS shots, ROUND(SUM(f.xg),2) AS xg
FROM fact_player_match f
JOIN dim_player p USING(player_id)
GROUP BY p.player_id,p.player_name
ORDER BY xg DESC;
```

Source: StatsBomb Open Data. Use the provider's logo on public analysis (see README).
