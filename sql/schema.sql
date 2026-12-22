PRAGMA foreign_keys=ON;
CREATE TABLE dim_team(team_id INTEGER PRIMARY KEY, team_name TEXT NOT NULL);
CREATE TABLE dim_player(player_id INTEGER PRIMARY KEY, player_name TEXT NOT NULL);
CREATE TABLE dim_match(
 match_id INTEGER PRIMARY KEY, competition TEXT NOT NULL, season TEXT NOT NULL,
 match_date TEXT NOT NULL, kick_off_local TEXT, stage TEXT NOT NULL,
 home_team_id INTEGER NOT NULL REFERENCES dim_team, away_team_id INTEGER NOT NULL REFERENCES dim_team,
 home_score INTEGER NOT NULL CHECK(home_score>=0), away_score INTEGER NOT NULL CHECK(away_score>=0),
 stadium TEXT, source_updated TEXT, CHECK(home_team_id<>away_team_id)
);
CREATE TABLE dim_event_type(event_type_id INTEGER PRIMARY KEY, event_type TEXT NOT NULL);
CREATE TABLE bridge_match_team(
 match_id INTEGER NOT NULL REFERENCES dim_match, team_id INTEGER NOT NULL REFERENCES dim_team,
 side TEXT NOT NULL CHECK(side IN ('home','away')), goals INTEGER NOT NULL CHECK(goals>=0),
 PRIMARY KEY(match_id,team_id), UNIQUE(match_id,side)
);
CREATE TABLE bridge_match_player(
 match_id INTEGER NOT NULL, team_id INTEGER NOT NULL, player_id INTEGER NOT NULL REFERENCES dim_player,
 jersey_number INTEGER, PRIMARY KEY(match_id,team_id,player_id),
 FOREIGN KEY(match_id,team_id) REFERENCES bridge_match_team(match_id,team_id)
);
CREATE TABLE fact_event(
 event_id TEXT PRIMARY KEY, match_id INTEGER NOT NULL,
 event_index INTEGER NOT NULL CHECK(event_index>0), period INTEGER NOT NULL CHECK(period BETWEEN 1 AND 5),
 clock_timestamp TEXT NOT NULL, minute INTEGER NOT NULL CHECK(minute>=0),
 second INTEGER NOT NULL CHECK(second BETWEEN 0 AND 59),
 event_type_id INTEGER NOT NULL REFERENCES dim_event_type,
 team_id INTEGER NOT NULL, player_id INTEGER REFERENCES dim_player,
 possession_id INTEGER, possession_team_id INTEGER REFERENCES dim_team,
 play_pattern TEXT, position_name TEXT, x REAL, y REAL, end_x REAL, end_y REAL,
 duration_seconds REAL, under_pressure INTEGER NOT NULL CHECK(under_pressure IN (0,1)),
 outcome TEXT, pass_completed INTEGER CHECK(pass_completed IN (0,1)),
 shot_xg REAL CHECK(shot_xg BETWEEN 0 AND 1), shot_goal INTEGER CHECK(shot_goal IN (0,1)),
 UNIQUE(match_id,event_index),
 FOREIGN KEY(match_id,team_id) REFERENCES bridge_match_team(match_id,team_id),
 FOREIGN KEY(match_id,team_id,player_id) REFERENCES bridge_match_player(match_id,team_id,player_id),
 -- Preserve marginal provider coordinates; reject values outside a 0.5-unit tolerance.
 CHECK((x IS NULL AND y IS NULL) OR (x IS NOT NULL AND y IS NOT NULL AND x BETWEEN -0.5 AND 120.5 AND y BETWEEN -0.5 AND 80.5)),
 CHECK((end_x IS NULL AND end_y IS NULL) OR (end_x IS NOT NULL AND end_y IS NOT NULL AND end_x BETWEEN -0.5 AND 120.5 AND end_y BETWEEN -0.5 AND 80.5))
);
CREATE INDEX ix_event_match_team ON fact_event(match_id,team_id);
CREATE INDEX ix_event_player ON fact_event(player_id,match_id);
CREATE INDEX ix_event_type ON fact_event(event_type_id);
CREATE TABLE source_file(path TEXT PRIMARY KEY, source_url TEXT NOT NULL, sha256 TEXT NOT NULL, bytes INTEGER NOT NULL, rows INTEGER NOT NULL, retrieved_at_utc TEXT NOT NULL);
CREATE TABLE build_metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);
