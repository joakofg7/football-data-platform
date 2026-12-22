"""Small synthetic fixtures test state transitions; optional real warehouse assertions."""
from __future__ import annotations
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from fdp.source import ROOT, CONFIG, atomic_json, digest, files_for
from fdp.platform import run, status_report, export, QualityFailure

def fixture_config(n=1, cid=43, sid=106, rev="a"):
    return {**CONFIG,"revision":rev*40,"competition_id":cid,"season_id":sid,
        "competition_name":f"Fixture {cid}","season":str(sid),"expected_matches":n,"expected_teams":2}

def make_snapshot(raw,config,mids,*,xg=.2,bad_score=False,coordinate=30):
    """Fabricated data only for testing transaction behaviour, not portfolio statistics."""
    matches=[]
    for mid in mids:
        matches.append({"match_id":mid,"match_date":"2022-01-01","kick_off":"12:00:00",
            "competition":{"competition_id":config["competition_id"],"competition_name":config["competition_name"]},
            "season":{"season_id":config["season_id"],"season_name":config["season"]},
            "competition_stage":{"name":"Fixture test"},"home_team":{"home_team_id":1,"home_team_name":"A"},
            "away_team":{"away_team_id":2,"away_team_name":"B"},"home_score":2 if bad_score else 1,"away_score":0})
        atomic_json(raw/f"events/{mid}.json",[{"id":f"{mid}-shot","index":1,"period":1,"timestamp":"00:00:01.000","minute":0,"second":1,
            "type":{"id":16,"name":"Shot"},"team":{"id":1,"name":"A"},"player":{"id":10,"name":"P"},
            "possession_team":{"id":1,"name":"A"},"location":[coordinate,40],
            "shot":{"statsbomb_xg":xg,"outcome":{"name":"Goal"}}}])
        atomic_json(raw/f"lineups/{mid}.json",[{"team_id":1,"lineup":[{"player_id":10,"player_name":"P","jersey_number":9}]},{"team_id":2,"lineup":[{"player_id":20,"player_name":"Q","jersey_number":1}]}])
    atomic_json(raw/"matches.json",matches)
    atomic_json(raw/"competitions.json",[{"competition_id":config["competition_id"],"season_id":config["season_id"]}])
    paths=files_for(matches,config)
    base="https://raw.githubusercontent.com/hudl/open-data/"+config["revision"]+"/data/"
    atomic_json(raw/"manifest.json",{"source":config,"files":[{"path":path,"url":base+src,"sha256":digest(raw/path),
        "bytes":(raw/path).stat().st_size,"rows":len(json.loads((raw/path).read_text())),"retrieved_at_utc":"2022-01-01T00:00:00Z"} for path,src in paths.items()]})
    return raw

class IncrementalTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name);self.out=self.root/"output"
    def tearDown(self): self.temp.cleanup()
    def data(self,config,mids,folder="raw",**kwargs): return make_snapshot(self.root/folder,config,mids,**kwargs)
    def ingest(self,config,mids,folder="raw",**kwargs): return run(self.out,self.data(config,mids,folder,**kwargs),config,offline=True)
    def scalar(self,sql):
        with sqlite3.connect(self.out/"warehouse.sqlite") as db: return db.execute(sql).fetchone()[0]
    def test_insert_then_noop_preserves_fact_state(self):
        c=fixture_config()
        first=self.ingest(c,[1]); second=self.ingest(c,[1])
        self.assertEqual(first["counts"],{"inserted":1,"updated":0,"unchanged":0,"removed":0})
        self.assertEqual(second["counts"],{"inserted":0,"updated":0,"unchanged":1,"removed":0})
        self.assertEqual(self.scalar("SELECT last_changed_run_id FROM match_state"),first["run_id"])
    def test_new_source_revision_does_not_replace_identical_facts(self):
        c=fixture_config(); first=self.ingest(c,[1]); c2=fixture_config(rev="b")
        result=self.ingest(c2,[1],"revision-b")
        self.assertEqual(result["counts"]["unchanged"],1)
        self.assertEqual(self.scalar("SELECT source_revision FROM partition_state"),"b"*40)
        self.assertEqual(self.scalar("SELECT last_changed_run_id FROM match_state"),first["run_id"])
    def test_changed_match_replaced_not_duplicated(self):
        c=fixture_config();self.ingest(c,[1])
        c2=fixture_config(rev="b");r=self.ingest(c2,[1],"changed",xg=.35)
        self.assertEqual(r["counts"]["updated"],1)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM fact_event"),1)
        self.assertEqual(self.scalar("SELECT shot_xg FROM fact_event"),.35)
    def test_add_partition_preserves_prior_matches(self):
        c=fixture_config();self.ingest(c,[1])
        r=self.ingest(fixture_config(cid=55,sid=282),[2],"second")
        self.assertEqual(r["summary"]["matches"],2)
        self.assertEqual(r["summary"]["partitions"],2)
        self.assertEqual(r["summary"]["unique_teams"],2)
    def test_scoped_removal_requires_consent(self):
        c=fixture_config(n=2); self.ingest(c,[1,2])
        c2=fixture_config(n=1,rev="b");p=self.data(c2,[1],"smaller")
        with self.assertRaisesRegex(ValueError,"removed matches"): run(self.out,p,c2,offline=True)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM dim_match"),2)
        r=run(self.out,p,c2,offline=True,allow_removals=True)
        self.assertEqual(r["counts"]["removed"],1)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM dim_match"),1)
    def test_quality_gate_rolls_back_replacement(self):
        c=fixture_config();first=self.ingest(c,[1])
        c2=fixture_config(rev="b")
        with self.assertRaises(QualityFailure): self.ingest(c2,[1],"bad",bad_score=True)
        self.assertEqual(self.scalar("SELECT home_score FROM dim_match"),1)
        self.assertEqual(self.scalar("SELECT source_revision FROM partition_state"),"a"*40)
        report=status_report(self.out)
        self.assertEqual(report["runs"][0]["status"],"FAILED")
        self.assertEqual(report["warehouse_last_committed_run"],first["run_id"])
        self.assertEqual(report["current_quality"]["status"],"PASS")
    def test_source_error_and_recovery(self):
        c=fixture_config();self.ingest(c,[1])
        with self.assertRaises(FileNotFoundError): run(self.out,self.root/"missing",c,offline=True)
        self.assertEqual(status_report(self.out)["runs"][0]["status"],"FAILED")
        self.ingest(c,[1]);self.assertEqual(status_report(self.out)["runs"][0]["status"],"SUCCEEDED")
    def test_marginal_coordinate_preserved_and_flagged(self):
        c=fixture_config();self.ingest(c,[1],coordinate=120.1)
        self.assertEqual(self.scalar("SELECT x FROM fact_event"),120.1)
        r=status_report(self.out)["current_quality"]
        self.assertEqual(r["warnings"][0]["affected_events"],1)
    def test_excess_coordinate_rollback(self):
        c=fixture_config();self.ingest(c,[1])
        c2=fixture_config(rev="b")
        with self.assertRaises(sqlite3.IntegrityError): self.ingest(c2,[1],"bad-coord",coordinate=121)
        self.assertEqual(self.scalar("SELECT x FROM fact_event"),30)
    def test_export_manifest_matches_files(self):
        c=fixture_config();self.ingest(c,[1])
        result=export(self.out)
        manifest=json.loads((self.out/"bi/manifest.json").read_text())
        self.assertEqual(result["warehouse_run_id"],manifest["warehouse_run_id"])
        self.assertNotIn("fact_event.csv",[r["file"] for r in manifest["files"]])
        self.assertTrue(all(digest(self.out/"bi"/r["file"])==r["sha256"] for r in manifest["files"]))
    def test_cross_partition_id_collision_rejected(self):
        c=fixture_config();self.ingest(c,[1]);c2=fixture_config(cid=55,sid=282)
        with self.assertRaisesRegex(ValueError,"another partition"):self.ingest(c2,[1],"collision")
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM partition_state"),1)

@unittest.skipUnless(os.environ.get("FDP_PLATFORM_REAL")=="1","Run after complete Phase 2 two-partition ingestion")
class RealPlatformTests(unittest.TestCase):
    def test_expected_coverage_and_noops(self):
        out=ROOT/"output/platform";r=status_report(out);q=r["current_quality"]
        self.assertEqual(q["status"],"PASS")
        self.assertEqual(q["summary"]["matches"],115)
        self.assertEqual({p["partition_key"]:p["matches"] for p in q["partitions"]},{"43-106":64,"55-282":51})
        self.assertTrue(any(x["status"]=="SUCCEEDED" and x["unchanged"]==64 and x["inserted"]==0 for x in r["runs"]))
        self.assertTrue(any(x["status"]=="SUCCEEDED" and x["unchanged"]==51 and x["inserted"]==0 for x in r["runs"]))
        self.assertTrue(r["ledger_matches_committed_run"])
    def test_phase1_unchanged(self):
        out=ROOT/"output/platform";q=status_report(out)["current_quality"]
        self.assertEqual(next(p["events"] for p in q["partitions"] if p["partition_key"]=="43-106"),234637)
