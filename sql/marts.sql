-- Exclude period 5 (shoot-outs) from regulation and extra-time analysis.
CREATE VIEW v_events AS
SELECT e.*, t.event_type FROM fact_event e JOIN dim_event_type t USING(event_type_id);

CREATE VIEW fact_team_match AS
WITH agg AS (
 SELECT match_id,team_id,COUNT(*) AS events,
 SUM(event_type='Pass') AS passes_attempted,
 SUM(CASE WHEN event_type='Pass' THEN pass_completed ELSE 0 END) AS passes_completed,
 SUM(event_type='Shot') AS shots,
 SUM(COALESCE(shot_xg,0)) AS xg,
 SUM(COALESCE(shot_goal,0)) AS shot_goals,
 SUM(event_type='Own Goal For') AS own_goals_for,
 SUM(event_type='Own Goal Against') AS own_goals_against,
 SUM(event_type='Pressure') AS pressures,
 SUM(event_type='Carry') AS carries
 FROM v_events WHERE period<5 GROUP BY match_id,team_id
)
SELECT b.match_id,b.team_id,b.side,b.goals,
 opponent.team_id AS opponent_team_id,opponent.goals AS goals_against,
 COALESCE(a.events,0) AS events,COALESCE(a.passes_attempted,0) AS passes_attempted,
 COALESCE(a.passes_completed,0) AS passes_completed,
 COALESCE(a.shots,0) AS shots,COALESCE(a.xg,0.0) AS xg,
 COALESCE(a.shot_goals,0) AS shot_goals,COALESCE(a.own_goals_for,0) AS own_goals_for,
 COALESCE(a.own_goals_against,0) AS own_goals_against,
 COALESCE(a.pressures,0) AS pressures,COALESCE(a.carries,0) AS carries
FROM bridge_match_team b
JOIN bridge_match_team opponent ON opponent.match_id=b.match_id AND opponent.team_id<>b.team_id
LEFT JOIN agg a ON a.match_id=b.match_id AND a.team_id=b.team_id;

CREATE VIEW fact_player_match AS
SELECT match_id,team_id,player_id,COUNT(*) AS events,
 SUM(event_type='Pass') AS passes_attempted,
 SUM(CASE WHEN event_type='Pass' THEN pass_completed ELSE 0 END) AS passes_completed,
 SUM(event_type='Shot') AS shots,
 SUM(COALESCE(shot_xg,0)) AS xg,
 SUM(COALESCE(shot_goal,0)) AS shot_goals,
 SUM(event_type='Pressure') AS pressures,
 SUM(event_type='Carry') AS carries
FROM v_events WHERE period<5 AND player_id IS NOT NULL GROUP BY match_id,team_id,player_id;
