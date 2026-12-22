"""Private Power BI export, model contract, visual geometry and field bindings."""
import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fdp import platform, powerbi
from test_incremental import fixture_config, make_snapshot

class PowerBIExportTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        cfg=fixture_config()
        platform.run(self.root/"warehouse",make_snapshot(self.root/"raw",cfg,[1]),cfg,offline=True)
        self.data=self.root/"data"
        self.evidence=powerbi.export_data(self.root/"warehouse",self.data)
    def tearDown(self):
        self.temp.cleanup()
    def test_curated_data_reconciles(self):
        m=self.evidence["metrics"]
        self.assertEqual(m["matches"],1)
        self.assertEqual(m["goals"],1)
        self.assertEqual(m["team_match_rows"],2)
        self.assertAlmostEqual(m["xg"],0.2)
        self.assertEqual(m["source_events"],1)
        self.assertEqual(len(self.evidence["files"]),9)
        self.assertEqual(len(list(self.data.glob("*.sqlite"))),0)
        self.assertNotIn("fact_event.csv",[p.name for p in self.data.iterdir()])
    def test_duplicate_team_match_rejected(self):
        f=self.data/"team_match.csv"
        with f.open(encoding="utf-8-sig",newline="") as s:
            rows=list(csv.reader(s))
        with f.open("a",encoding="utf-8",newline="") as s:
            csv.writer(s).writerow(rows[1])
        with self.assertRaisesRegex(ValueError,"Duplicate/blank grain"):
            powerbi.validate_data(self.data)
    def test_score_reconciliation_rejects_changed_goals(self):
        f=self.data/"team_match.csv"
        with f.open(encoding="utf-8-sig",newline="") as s:
            rows=list(csv.reader(s))
        rows[1][rows[0].index("goals")]="7"
        with f.open("w",encoding="utf-8-sig",newline="") as s:
            csv.writer(s).writerows(rows)
        with self.assertRaisesRegex(ValueError,"score reconciliation"):
            powerbi.validate_data(self.data)
    def test_unreconciled_ledger_rejected(self):
        r=platform.status_report(self.root/"warehouse")
        r["ledger_matches_committed_run"]=False
        with patch.object(platform,"status_report",return_value=r):
            with self.assertRaisesRegex(ValueError,"reconciled"):
                powerbi.export_data(self.root/"warehouse",self.root/"invalid")

class PowerBIModelTests(unittest.TestCase):
    def test_all_visual_fields_and_layouts_valid(self):
        p=powerbi.make_pages()
        model=powerbi.make_model("__FDP_DATA_FOLDER__")
        info=powerbi.check_report(model,p)
        self.assertEqual(info["pages"],4)
        self.assertEqual(info["tables"],9)
        self.assertEqual(info["relationships"],5)
        self.assertGreater(info["visuals"],40)
        self.assertEqual(info["layout_and_bindings"],"PASS")
    def test_case_insensitive_measure_column_collision_rejected(self):
        model=powerbi.make_model("x")
        snapshot=next(t for t in model["model"]["tables"] if t["name"]=="Snapshot")
        snapshot["measures"].append(powerbi.measure("sOuRcE fIlEs","1"))
        with self.assertRaisesRegex(ValueError,"Measure/column name collision"):
            powerbi.check_report(model,powerbi.make_pages())
    def test_duplicate_measure_names_across_tables_rejected(self):
        model=powerbi.make_model("x")
        snapshot=next(t for t in model["model"]["tables"] if t["name"]=="Snapshot")
        snapshot["measures"].append(powerbi.measure("gOaLs","1"))
        with self.assertRaisesRegex(ValueError,"Duplicate measure name across model"):
            powerbi.check_model_names(model)
    def test_duplicate_case_insensitive_column_and_table_names_rejected(self):
        model=powerbi.make_model("x")
        table=model["model"]["tables"][0]
        table["columns"].append({**table["columns"][0],"name":table["columns"][0]["name"].swapcase()})
        with self.assertRaisesRegex(ValueError,"Duplicate name in Match columns"):
            powerbi.check_model_names(model)
        model=powerbi.make_model("x")
        table=model["model"]["tables"][0]
        model["model"]["tables"].append({**table,"name":table["name"].swapcase()})
        with self.assertRaisesRegex(ValueError,"Duplicate name in model tables"):
            powerbi.check_model_names(model)
    def test_no_fact_to_fact_join_or_bidirectional_filters(self):
        model=powerbi.make_model("__FDP_DATA_FOLDER__")["model"]
        self.assertTrue(all(r["toTable"] in ("Match","Team","Player") for r in model["relationships"]))
        self.assertTrue(all(r["crossFilteringBehavior"]=="oneDirection" for r in model["relationships"]))
        self.assertTrue(all(r["toCardinality"]=="one" for r in model["relationships"]))
    def test_visual_invalid_binding_fails(self):
        p=powerbi.make_pages()
        target=next(v for v in p[0].visuals if v["visual"]["visualType"]=="cardVisual")
        target["visual"]["query"]["queryState"]["Data"]["projections"][0]["field"]["Measure"]["Property"]="Missing"
        with self.assertRaisesRegex(ValueError,"Invalid visual binding"):
            powerbi.check_report(powerbi.make_model("x"),p)
    def test_duplicate_visual_ids_rejected(self):
        p=powerbi.make_pages()
        p[0].visuals[1]["name"]=p[0].visuals[0]["name"]
        with self.assertRaisesRegex(ValueError,"Duplicate visual ID"):
            powerbi.check_report(powerbi.make_model("x"),p)
    def test_overlapping_visual_fails(self):
        p=powerbi.make_pages()
        p[0].visuals[1]["position"]=p[0].visuals[0]["position"].copy()
        with self.assertRaisesRegex(ValueError,"Overlapping"):
            powerbi.check_report(powerbi.make_model("x"),p)
    def test_flat_table_keeps_all_measure_bindings_without_active_hierarchy(self):
        for page in powerbi.make_pages()[:3]:
            table=next(v for v in page.visuals if v["visual"]["visualType"]=="tableEx")
            projections=table["visual"]["query"]["queryState"]["Values"]["projections"]
            self.assertGreaterEqual(len(projections),7)
            self.assertGreaterEqual(sum("Measure" in p["field"] for p in projections),5)
            self.assertTrue(all("active" not in p for p in projections))
    def test_report_contains_native_slicers_and_visuals(self):
        pages=powerbi.make_pages()
        for p in pages[:3]:
            self.assertGreaterEqual(sum(v["visual"]["visualType"]=="slicer" for v in p.visuals),3)
        self.assertNotIn("slicer", [v["visual"]["visualType"] for v in pages[3].visuals])
        self.assertTrue(all(v["name"].isalnum() and len(v["name"])==20 for p in pages for v in p.visuals))
    def test_model_parameter_and_types(self):
        model=powerbi.make_model("C:/FDP/data")["model"]
        self.assertEqual(model["expressions"][0]["name"],"DataFolder")
        self.assertIn("IsParameterQuery=true",model["expressions"][0]["expression"])
        for table in model["tables"]:
            self.assertEqual(table["partitions"][0]["mode"],"import")
            self.assertIn("File.Contents(DataFolder"," ".join(table["partitions"][0]["source"]["expression"]))
            self.assertTrue(all(c["summarizeBy"]=="none" for c in table["columns"]))

import os
@unittest.skipUnless(os.environ.get("FDP_PLATFORM_REAL")=="1","Run after complete Phase 2 two-partition ingestion")
class RealPowerBIExportTests(unittest.TestCase):
    def test_real_bi_reconciliation(self):
        with tempfile.TemporaryDirectory() as td:
            out=Path(td)/"data"
            result=powerbi.export_data(powerbi.ROOT/"output/platform",out)
            m=result["metrics"]
            self.assertEqual((m["matches"],m["teams"],m["goals"]),(115,44,289))
            self.assertEqual((m["shots"],m["source_events"],m["team_match_rows"],m["player_match_rows"]),(2769,422561,230,3587))
            self.assertAlmostEqual(m["xg"],276.712512,places=6)
            self.assertAlmostEqual(m["xg"],m["player_xg"],places=6)
            self.assertEqual((m["passes_attempted"],m["passes_completed"]),(122403,101720))
            self.assertEqual((result["checks_passed"],result["checks_total"],result["nonblocking_warnings"]),(29,29,1))
