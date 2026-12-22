import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fdp.source import ROOT, CONFIG, digest, verify, atomic_json, files_for, BASE
from fdp.build import event_row

def sample_event(typ, idx, *, period=1, **payload):
    ids={"Pass":30,"Shot":16,"Pressure":17}
    e={"id":f"test-{idx}","index":idx,"period":period,"timestamp":"00:00:10.000",
       "minute":0,"second":10,"type":{"id":ids[typ],"name":typ},"team":{"id":1,"name":"A"},
       "player":{"id":10,"name":"P"},"possession_team":{"id":1,"name":"A"},
       "location":[30,40],"possession":1}
    e[typ.lower()]=payload
    return e

class WarehouseTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.executescript((ROOT/"sql/schema.sql").read_text())
        self.db.executemany("INSERT INTO dim_team VALUES (?,?)",[(1,"A"),(2,"B")])
        self.db.execute("INSERT INTO dim_player VALUES (10,'P')")
        self.db.execute("INSERT INTO dim_match VALUES (1,'Synthetic test','2022','2022-01-01',NULL,'Test',1,2,1,0,NULL,NULL)")
        self.db.executemany("INSERT INTO bridge_match_team VALUES (?,?,?,?)",[(1,1,"home",1),(1,2,"away",0)])
        self.db.execute("INSERT INTO bridge_match_player VALUES (1,1,10,9)")
        self.db.executemany("INSERT INTO dim_event_type VALUES (?,?)",[(30,"Pass"),(16,"Shot"),(17,"Pressure")])
        self.db.executescript((ROOT/"sql/marts.sql").read_text())

    def tearDown(self):
        self.db.close()

    def add(self,e):
        self.db.execute("INSERT INTO fact_event VALUES ("+",".join("?"*24)+")",event_row(1,e))

    def test_completed_and_incomplete_pass(self):
        self.add(sample_event("Pass",1,end_location=[49,40]))
        self.add(sample_event("Pass",2,outcome={"name":"Incomplete"},end_location=[50,40]))
        self.assertEqual(self.db.execute("SELECT passes_attempted,passes_completed FROM fact_team_match WHERE team_id=1").fetchone(),(2,1))
        self.assertEqual(self.db.execute("SELECT outcome FROM fact_event WHERE event_index=1").fetchone(),(None,))

    def test_shootout_excluded(self):
        self.add(sample_event("Shot",1,statsbomb_xg=.2,outcome={"name":"Goal"},end_location=[120,40,1]))
        self.add(sample_event("Shot",2,period=5,statsbomb_xg=.8,outcome={"name":"Goal"}))
        self.assertEqual(self.db.execute("SELECT shots,xg,shot_goals,goals FROM fact_team_match WHERE team_id=1").fetchone(),(1,.2,1,1))
        self.assertEqual(self.db.execute("SELECT count(*) FROM fact_event").fetchone()[0],2)

    def test_empty_opponent_preserved(self):
        self.add(sample_event("Pressure",1))
        self.assertEqual(self.db.execute("SELECT team_id,events FROM fact_team_match ORDER BY team_id").fetchall(),[(1,1),(2,0)])

    def test_missing_player_allowed(self):
        event=sample_event("Pressure",1)
        del event["player"]
        self.add(event)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM fact_player_match").fetchone()[0],0)

    def test_duplicate_event_rejected(self):
        self.add(sample_event("Pass",1))
        with self.assertRaises(sqlite3.IntegrityError):
            self.add(sample_event("Pass",1))

    def test_invalid_xg_rejected(self):
        with self.assertRaises(sqlite3.IntegrityError): self.add(sample_event("Shot",1,statsbomb_xg=1.5))

    def test_unregistered_player_rejected(self):
        event=sample_event("Pass",1)
        event["player"]={"id":99,"name":"Not in roster"}
        with self.assertRaises(sqlite3.IntegrityError): self.add(event)

    def test_invalid_team_rejected(self):
        event=sample_event("Pass",1)
        event["team"]={"id":2,"name":"B"}
        with self.assertRaises(sqlite3.IntegrityError): self.add(event)

    def test_missing_location_preserved(self):
        e=sample_event("Pressure",1)
        del e["location"]
        self.add(e)
        self.assertEqual(self.db.execute("SELECT x,y,end_x,end_y FROM fact_event").fetchone(),(None,)*4)

class IntegrityTests(unittest.TestCase):
    def test_tampered_snapshot_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            raw=Path(td)
            files={"matches.json":[{"match_id":1}],"competitions.json":[{"competition_id":43}],
                   "events/1.json":[{"id":"one"}],"lineups/1.json":[{"team_id":1}]}
            for p,data in files.items(): atomic_json(raw/p,data)
            paths=files_for(files["matches.json"])
            manifest={"source":CONFIG, "files":[{"path":p,"url":BASE+paths[p],"sha256":digest(raw/p),"bytes":(raw/p).stat().st_size,"rows":len(data),"retrieved_at_utc":"2022-01-01T00:00:00Z"} for p,data in files.items()]}
            atomic_json(raw/"manifest.json",manifest)
            verify(raw)
            atomic_json(raw/"events/1.json",[{"id":"tampered"}])
            with self.assertRaises(ValueError): verify(raw)

@unittest.skipUnless(os.environ.get("FDP_REAL_DATA")=="1","Run locally after fetching and building")
class RealSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.report=json.loads((ROOT/"output/quality_report.json").read_text())
        self.db=sqlite3.connect(f"file:{ROOT / 'output/football.sqlite'}?mode=ro",uri=True)
    def tearDown(self): self.db.close()
    def test_quality_gate(self):
        self.assertEqual(self.report["status"],"PASS")
        self.assertTrue(all(c["passed"] for c in self.report["checks"]))
    def test_event_total_and_source_rows(self):
        manifest=verify(ROOT/"data/raw")
        expected=sum(r["rows"] for r in manifest["files"] if r["path"].startswith("events/"))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM fact_event").fetchone()[0],expected)
        self.assertEqual(expected,self.report["summary"]["events"])
    def test_goals_not_shootout(self):
        self.assertEqual(self.db.execute("SELECT SUM(goals) FROM fact_team_match").fetchone()[0],172)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM fact_team_match WHERE goals<>shot_goals+own_goals_for").fetchone()[0],0)
    def test_retained_shootout_rows(self):
        self.assertGreater(self.db.execute("SELECT COUNT(*) FROM fact_event WHERE period=5").fetchone()[0],0)
        self.assertEqual(self.db.execute("SELECT SUM(events) FROM fact_team_match").fetchone()[0],self.db.execute("SELECT COUNT(*) FROM fact_event WHERE period<5").fetchone()[0])

if __name__=="__main__": unittest.main()
