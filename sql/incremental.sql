-- State of the warehouse at the last committed load of each source partition.
CREATE TABLE IF NOT EXISTS partition_state(
 partition_key TEXT PRIMARY KEY, competition_id INTEGER NOT NULL, season_id INTEGER NOT NULL,
 competition_name TEXT NOT NULL, season_name TEXT NOT NULL, source_revision TEXT NOT NULL,
 expected_matches INTEGER NOT NULL CHECK(expected_matches>0),
 expected_teams INTEGER NOT NULL CHECK(expected_teams>0),
 manifest_sha256 TEXT NOT NULL, last_run_id TEXT NOT NULL,
 UNIQUE(competition_id, season_id)
);
CREATE TABLE IF NOT EXISTS match_state(
 match_id INTEGER PRIMARY KEY REFERENCES dim_match,
 partition_key TEXT NOT NULL REFERENCES partition_state,
 fingerprint TEXT NOT NULL, expected_events INTEGER NOT NULL CHECK(expected_events>0),
 expected_roster_rows INTEGER NOT NULL CHECK(expected_roster_rows>0),
 last_changed_run_id TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_match_state_partition ON match_state(partition_key);
